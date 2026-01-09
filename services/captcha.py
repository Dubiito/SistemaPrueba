"""
Servicio de resolución de CAPTCHA.

Proporciona clases base y utilidades para resolver CAPTCHAs de reCAPTCHA v2.
"""
import asyncio
import hashlib
from dataclasses import dataclass, field

import aiohttp
import numpy as np
from playwright.async_api import Page, FrameLocator

from core.logging_config import get_logger, AsyncPrintLock

logger = get_logger(__name__)


# ==================== CONFIGURACIÓN ====================

@dataclass
class CaptchaConfig:
    """Configuración compartida para resolución de CAPTCHA."""
    
    target_mappings: dict[str, int] = field(default_factory=lambda: {
        "bicicleta": 1, "bicycle": 1,
        "automóvil": 2, "automóviles": 2, "car": 2, "taxi": 2, "taxis": 2, "coches": 2,
        "motocicleta": 3, "motocicletas": 3, "motorcycle": 3,
        "autobús": 5, "autobuses": 5, "bus": 5,
        "bote": 8, "boat": 8,
        "semáforo": 9, "semáforos": 9, "traffic light": 9,
        "boca de incendio": 10, "boca de incendios": 10, "fire hydrant": 10,
        "cruce peatonal": 1000, "cruces peatonales": 1000, "crosswalk": 1000,
        "escalera": 1000, "chimenea": 1000, "tractor": 1000
    })
    
    target_mappings_server: dict[str, int] = field(default_factory=lambda: {
        "bicycle": 1, "bus": 5, "boat": 8, "car": 2,
        "fire hydrant": 10, "motorcycle": 3, "traffic light": 9
    })
    
    solver_url: str = "http://hs-ml-tng-01:5300/api/ImgRec"
    solver_timeout: int = 10


# ==================== CLASE BASE PARA CAPTCHA ====================

class BaseCaptchaSolver:
    """Clase base con funcionalidades comunes para resolver CAPTCHA."""
    
    def __init__(self, config: CaptchaConfig | None = None):
        self.config = config or CaptchaConfig()
        self._http_session: aiohttp.ClientSession | None = None
        self._processed_image_hashes: set = set()
        
    def reset_processed_images(self) -> None:
        """Limpia el historial de imágenes procesadas."""
        self._processed_image_hashes.clear()
    
    def _compute_image_hash(self, base64_string: str) -> str:
        """Calcula un hash MD5 de la imagen para identificarla de forma única."""
        return hashlib.md5(base64_string.encode()).hexdigest()
    
    def is_image_processed(self, base64_string: str) -> bool:
        """Verifica si una imagen ya fue procesada."""
        img_hash = self._compute_image_hash(base64_string)
        return img_hash in self._processed_image_hashes
    
    def mark_image_processed(self, base64_string: str) -> str:
        """Marca una imagen como procesada y retorna su hash."""
        img_hash = self._compute_image_hash(base64_string)
        self._processed_image_hashes.add(img_hash)
        return img_hash
    
    async def imagen_base64_filtered(self, challenge_frame: FrameLocator) -> dict[str, str]:
        """
        Obtiene imágenes del CAPTCHA filtrando las ya procesadas.
        
        Returns:
            Dict con solo imágenes nuevas.
        """
        all_images = await self.imagen_base64(challenge_frame)
        
        new_images = {}
        for src, base64_data in all_images.items():
            if not self.is_image_processed(base64_data):
                new_images[src] = base64_data
                self.mark_image_processed(base64_data)
        
        return new_images
    
    async def _get_http_session(self) -> aiohttp.ClientSession:
        """Obtiene o crea una sesión HTTP reutilizable."""
        if self._http_session is None or self._http_session.closed:
            self._http_session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=self.config.solver_timeout)
            )
        return self._http_session
    
    async def close_session(self) -> None:
        """Cierra la sesión HTTP."""
        if self._http_session and not self._http_session.closed:
            await self._http_session.close()
    
    async def delay(self, mu: float = 0.3, sigma: float = 0.1) -> None:
        """Introduce un retraso aleatorio para simular comportamiento humano."""
        delay_time = max(0.1, np.random.normal(mu, sigma))
        await asyncio.sleep(delay_time)
    
    async def safe_click(self, context: FrameLocator, selector: str) -> bool:
        """
        Hace clic en un elemento con manejo de errores.
        
        Args:
            context: Frame donde buscar el elemento
            selector: Selector CSS del elemento
            
        Returns:
            True si el clic fue exitoso
        """
        try:
            element = context.locator(selector).first
            if not await element.is_visible(timeout=3000):
                return False
            
            box = await element.bounding_box()
            if box:
                await element.click(timeout=10000)
                return True
        except Exception as e:
            raise e
        return False
    
    async def get_target_num(self, frame: FrameLocator) -> tuple[int, str]:
        """
        Identifica el tipo de objeto solicitado en el CAPTCHA.
        
        Returns:
            Tupla (id_tipo, nombre_tipo)
        """
        try:
            target_element = frame.locator('//div[@id="rc-imageselect"]//strong').first
            if await target_element.is_visible(timeout=3000):
                target_text = (await target_element.text_content() or "").lower()
                for term, value in self.config.target_mappings.items():
                    if term in target_text:
                        return value, term
        except Exception as e:
            await AsyncPrintLock.print(f"Error detectando objeto: {e}")
            raise e
        
        return 1000, "desconocido"
    
    async def imagen_base64(self, challenge_frame: FrameLocator) -> dict[str, str]:
        """
        Convierte las imágenes del CAPTCHA a base64.
        
        Returns:
            Dict con {src: base64_data}
        """
        await self.delay(1.5, 0.3)
        result = {}
        
        try:
            img_elements = set(await challenge_frame.locator("#rc-imageselect-target img").all())

            for img in img_elements:
                try:
                    src = await img.get_attribute("src", timeout=2000)
                    if not src:
                        continue
                    base64_data = await img.evaluate("""
                        (img) => {
                            return new Promise((resolve, reject) => {
                                // Si la imagen ya está cargada
                                if (img.complete && img.naturalWidth > 0) {
                                    try {
                                        const canvas = document.createElement('canvas');
                                        canvas.width = img.naturalWidth;
                                        canvas.height = img.naturalHeight;
                                        const ctx = canvas.getContext('2d');
                                        ctx.drawImage(img, 0, 0);
                                        const dataURL = canvas.toDataURL('image/jpeg', 0.95);
                                        resolve(dataURL.split(',')[1]);
                                    } catch (e) {
                                        reject(e);
                                    }
                                } else {
                                    // Esperar a que cargue
                                    img.onload = () => {
                                        try {
                                            const canvas = document.createElement('canvas');
                                            canvas.width = img.naturalWidth;
                                            canvas.height = img.naturalHeight;
                                            const ctx = canvas.getContext('2d');
                                            ctx.drawImage(img, 0, 0);
                                            const dataURL = canvas.toDataURL('image/jpeg', 0.95);
                                            resolve(dataURL.split(',')[1]);
                                        } catch (e) {
                                            reject(e);
                                        }
                                    };
                                    img.onerror = reject;
                                }
                            });
                        }
                    """)
                    if base64_data:
                        result[src] = base64_data
                except Exception:
                    continue
        except Exception as e:
            raise e

        return result
    
    async def req_solver_server(
        self, 
        base64_string: str, 
        target_type_id: int,
        nombre_modelo: str = "",
        is_cuadrados: int = 4, 
        reduccion: bool = False
    ) -> list[int] | None:
        """
        Envía la imagen del CAPTCHA al servidor de resolución.
        
        Args:
            base64_string: Imagen en base64
            target_type_id: ID del tipo de objeto a buscar
            nombre_modelo: Nombre del modelo (opcional)
            is_cuadrados: Número de filas/columnas
            reduccion: Si aplicar reducción
            
        Returns:
            Lista de índices de celdas a seleccionar, o None
        """
        query = next(
            (term for term, value in self.config.target_mappings_server.items() 
             if target_type_id == value), 
            "unknown"
        )
        
        payload = {
            "cmd": "objdetect",
            "reduction": reduccion,
            "query": query,
            "rows": is_cuadrados,
            "cols": is_cuadrados,
            "type": "image/jpeg",
            "img": base64_string
        }
        
        if target_type_id == 80 and nombre_modelo:
            payload["model"] = nombre_modelo
        
        try:
            session = await self._get_http_session()
            async with session.post(self.config.solver_url, json=payload) as response:
                if response.status != 200:
                    return None
                
                text = await response.text()
                if not text.strip() or text.strip() == "[]":
                    return None
                
                try:
                    import json
                    vjson = dict(json.loads(text)[0])
                except Exception:
                    return None
                
                if not isinstance(vjson, dict) or len(vjson) == 0:
                    return None
                
                tile_check_data: dict = vjson.get("TileCheck", {})
                if not tile_check_data:
                    return None
                
                return [int(idx) + 1 for idx, checked in tile_check_data.items() if checked]
        except Exception as e:
            raise e
    
    async def detectar_iframe_captcha(
        self, 
        page: Page, 
        hilo_id: int
    ) -> FrameLocator | None:
        """
        Detecta y devuelve el frame del CAPTCHA.
        
        Args:
            page: Página de Playwright
            hilo_id: ID del hilo para logging
            
        Returns:
            FrameLocator del desafío, False si no hay CAPTCHA, None si error
        """
        await asyncio.sleep(1)
        
        try:
            title_iframe = ["reCAPTCHA", "checkbox"]
            
            # Verificar tráfico inusual
            if await page.locator('div.rc-doscaptcha-body-text').is_visible(timeout=1000):
                await AsyncPrintLock.print("Detectado mensaje de tráfico inusual.", hilo_id)
                return None
            
            # Intentar checkbox primero
            checkbox_iframe = page.locator("iframe[src*='recaptcha']").first
            is_challenge_iframe = await page.frame_locator("iframe[src*='bframe']").locator("//*[@id='rc-imageselect']").is_visible(timeout=2000)
            if await checkbox_iframe.is_visible(timeout=2000) and not is_challenge_iframe:
                for title in title_iframe:
                    checkbox_frame = page.frame_locator(f"iframe[src*='recaptcha'][title*='{title}']").first
                    if checkbox_frame:
                        await self.safe_click(checkbox_frame, "#recaptcha-anchor")
                        await asyncio.sleep(1)
                        break
            
            # Buscar iframe de desafío
            challenge_iframe = page.locator("iframe[src*='bframe']")
            if await challenge_iframe.is_visible(timeout=5000):
                challenge_frame = page.frame_locator("iframe[src*='bframe']")
                await challenge_frame.locator(".rc-imageselect-instructions").wait_for(timeout=8000)
                await AsyncPrintLock.print("Desafío CAPTCHA detectado.", hilo_id)
                return challenge_frame
            
            await AsyncPrintLock.print("No se detectó CAPTCHA.", hilo_id)
            return False  # False indica que no hay CAPTCHA
            
        except Exception as e:
            await AsyncPrintLock.print(f"Error al detectar CAPTCHA: {e}", hilo_id)
            raise e
    
    async def resolver_captcha(
        self,
        page: Page,
        hilo_id: int,
        max_intentos: int = 10
    ) -> bool:
        """
        Resuelve un CAPTCHA de forma genérica.
        
        Args:
            page: Página de Playwright
            hilo_id: ID del hilo
            max_intentos: Máximo de intentos
            on_success_callback: Callback opcional al resolver
            
        Returns:
            True si se resolvió exitosamente
        """
        dynamic: bool
        cuadrados: int 
        for intento in range(max_intentos):
            try:
                
                challenge_frame = await self.detectar_iframe_captcha(page, hilo_id)
                
                # Sin CAPTCHA
                if challenge_frame is False:
                    return True
                
                # Error en detección
                if challenge_frame is None:
                    return False
                
                target_type_id, _ = await self.get_target_num(challenge_frame)
                instructions = challenge_frame.locator(".rc-imageselect-instructions").first
                instr_text = ""
                if await instructions.is_visible():
                    instr_text = (await instructions.text_content() or "").lower()

                cuadrados = 4 if any(x in instr_text for x in ["cuadros", "cuadrados", "squares"]) else 3
                dynamic = True if any(x in instr_text for x in ["verificar", "verify"]) else False
                
                if not dynamic:
                    self.reset_processed_images()
                
                # Resolver
                if target_type_id == 1000:
                    await self.safe_click(challenge_frame, "#recaptcha-reload-button")
                    self.reset_processed_images()
                    continue

                # Obtener imagen
                base64_images = await self.imagen_base64_filtered(challenge_frame)
                if not base64_images:
                    await AsyncPrintLock.print("No hay imágenes nuevas para procesar", hilo_id)
                    await self.safe_click(challenge_frame, "#recaptcha-reload-button")
                    self.reset_processed_images()
                    await asyncio.sleep(1.5)
                    continue
                
                solver_response: list[dict] = []
                for src, base64_data in base64_images.items():
                    response = await self.req_solver_server(base64_data, target_type_id, "", cuadrados)
                    if response:
                        solver_response.append({"src": src, "tiles": response})
                
                if not solver_response:
                    await self.safe_click(challenge_frame, "#recaptcha-reload-button")
                    self.reset_processed_images()
                    continue
                
                for resp in solver_response:
                    for idx in resp["tiles"]:
                        await self.delay(0.5, 0.2)
                        await self.safe_click(
                            challenge_frame, 
                            f'(//div[@id="rc-imageselect-target"]//td)[{idx}]'
                        )
                
                await asyncio.sleep(2)

                while dynamic:
                    
                    challenge_frame_dynamic = await self.detectar_iframe_captcha(page, hilo_id)
                    base64_images_dynamic = await self.imagen_base64_filtered(challenge_frame_dynamic)
                    
                    if not base64_images_dynamic:
                        await AsyncPrintLock.print("No hay más imágenes nuevas - saliendo del modo dinámico", hilo_id)
                        break
                    
                    await AsyncPrintLock.print(f"CAPTCHA dinámico: {len(base64_images_dynamic)} imágenes nuevas", hilo_id)

                    new_responses = []
                    
                    for src, base64_data in base64_images_dynamic.items():
                        response = await self.req_solver_server(base64_data, target_type_id, "", 1)
                        if response:
                            new_responses.append({"src": src, "tiles": response})
                            
                    if not new_responses:
                        break
                    
                    for resp in new_responses:
                        src = resp["src"]
                        try:
                            element_father = challenge_frame.locator(f"//img[@src='{src}']//ancestor::td[@id]").first
                            if await element_father.is_visible(timeout=2000):
                                cell_id = await element_father.get_attribute("id")
                                if cell_id:
                                    idx = int(cell_id) + 1
                                    await self.delay(0.5, 0.2)
                                    await self.safe_click(
                                        challenge_frame, 
                                        f'(//div[@id="rc-imageselect-target"]//td)[{idx}]'
                                    )
                        except Exception as e:
                            await AsyncPrintLock.print(f"Error clickeando imagen dinámica: {e}", hilo_id)
                            raise e
                    
                    await asyncio.sleep(3)
                
                # Click en verificar
                await self.delay(2, 0.2)
                await self.safe_click(challenge_frame, "#recaptcha-verify-button")
                
                # Manejar errores
                error_locator = challenge_frame.locator("div.rc-imageselect-error-select-more")
                error_locator_dynamic = challenge_frame.locator("div.rc-imageselect-error-dynamic-more")
                if await error_locator.is_visible(timeout=2000):
                    print("Reintentando resolver CAPTCHA")
                    continue
                elif dynamic and await error_locator_dynamic.is_visible(timeout=2000):
                    print("Reintentando resolver CAPTCHA dinamico")
                    continue
                
                await asyncio.sleep(2)
                    
            except Exception as e:
                await AsyncPrintLock.print(f"Error en intento {intento + 1}: {e}", hilo_id)
                raise e
        
        await AsyncPrintLock.print(f"Máximo de intentos alcanzado ({max_intentos})", hilo_id)
        return False