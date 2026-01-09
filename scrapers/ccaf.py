"""
Scraper para consulta de Cajas de Compensación (CCAF).

Realiza scraping asíncrono con resolución de CAPTCHA para determinar
afiliación a cajas de compensación.
"""
import asyncio
from playwright.async_api import (
    async_playwright,
    Page
)
from core.logging_config import get_logger, AsyncPrintLock
from core.exceptions import ScraperException
from services.captcha import BaseCaptchaSolver, CaptchaConfig
from services.soap_async import enviar_soap_ccaf
from .config import SCRAPING

logger = get_logger(__name__)

class CCAFScraper(BaseCaptchaSolver):
    """Scraper para consulta de Cajas de Compensación."""
    
    def __init__(self, config: CaptchaConfig | None = None):
        super().__init__(config)
        self.flags = {
            "ind_andes": "0",
            "ind_araucana": "0",
            "ind_heroes": "0",
            "ind_18_sep": "0"
        }
    
    def reset_flags(self) -> None:
        """Reinicia los flags de afiliación."""
        self.flags = {
            "ind_andes": "0",
            "ind_araucana": "0",
            "ind_heroes": "0",
            "ind_18_sep": "0"
        }
    
    async def buscar_caja_afiliada(
        self, 
        page: Page, 
        rut: str, 
        hilo_id: int
    ) -> tuple[dict[str, str] | None, str | None]:
        """
        Analiza la página para determinar afiliación a cajas.
        
        Args:
            page: Página de Playwright
            rut: RUT consultado
            hilo_id: ID del hilo para logging
            
        Returns:
            Tupla (flags_dict, estado)
        """
        try:
            await asyncio.sleep(2)
            
            # Buscar contenedor de resultados
            resultado_container = page.locator(SCRAPING.INFO)
            
            if await resultado_container.is_visible():
                resultado_container = await resultado_container.locator("div.ok").all()
                if not resultado_container:
                    return self.flags.copy(), "no_afiliado"
                
                caja_patterns = {
                "ind_andes": ["andes"],
                "ind_araucana": ["araucana"],
                "ind_heroes": ["heroes"],
                "ind_18_sep": ["caja18", "caja2"]
                }
                
                for caja in resultado_container:
                    try:
                        link = caja.locator("a").first
                        href = (await link.get_attribute("href") or "").lower()
                        img = link.locator("img").first
                        src = (await img.get_attribute("src") or "").lower()
                        contenido = f"{href} {src}"
                        
                        for flag_key, patrones in caja_patterns.items():
                            if any(patron in contenido for patron in patrones):
                                self.flags[flag_key] = "1"
                    except ScraperException as e:
                        raise ScraperException("Error procesando caja", rut, hilo_id) from e
                
                await AsyncPrintLock.print(f"\n=== RESULTADO CCAF PARA RUT {rut} ===", hilo_id)
                for nombre, valor in [
                    ("Caja Los Andes", self.flags["ind_andes"]),
                    ("Caja La Araucana", self.flags["ind_araucana"]),
                    ("Caja Los Héroes", self.flags["ind_heroes"]),
                    ("Caja 18 de Septiembre", self.flags["ind_18_sep"])
                ]:
                    estado = "Afiliado" if valor == "1" else "No Afiliado"
                    await AsyncPrintLock.print(f"{estado} a {nombre}", hilo_id)
                
                estado = "afiliado" if any(v == "1" for v in self.flags.values()) else "no_afiliado"
                return self.flags.copy(), estado
            else:
                no_afiliado = page.locator('div:has-text("no se encuentra afiliado/a a ninguna Caja")')
                if await no_afiliado.count() > 0:
                    await AsyncPrintLock.print(f"RUT {rut}: Sin caja de compensación.", hilo_id)
                    return self.flags.copy(), "no_afiliado"
            
            # Si no hay contenedor visible
            await AsyncPrintLock.print(f"No se encontró contenedor de resultados", hilo_id)
            return None, None
            
        except ScraperException as e:
            raise ScraperException("Error en búsqueda CCAF", rut, hilo_id) from e

    async def ejecutar(
        self, 
        rut: str, 
        hilo_id: int,
        num_hilos: int,
        usar_proxy: bool = True
    ) -> tuple[dict[str, str] | None, str | None]:
        """
        Ejecuta el scraping completo de CCAF.
        
        Args:
            rut: RUT a consultar
            hilo_id: ID del hilo
            num_hilos: Número total de hilos
            usar_proxy: Si usar proxy
            
        Returns:
            Tupla (flags_dict, estado): La tupla devuelve un diccionario con los datos y un estado de la extracción de los datos
        """
        self.reset_flags()
        
        await AsyncPrintLock.print(f"Iniciando consulta CCAF para RUT {rut}", hilo_id)

        # Incializa el navegador Chromium con PlayWright para empezar Web Scraping
        async with async_playwright() as p:
            browser = None
            context = None
            page = None
            
            try:
                page, browser, context = await SCRAPING.launch_browser(p, num_hilos, hilo_id, usar_proxy)
                
                # Navegar a la página
                await page.goto(SCRAPING.URL, wait_until="load")
                await asyncio.sleep(2)
                
                # Llenar formulario
                input_rut = page.locator(SCRAPING.INPUT)
                if await input_rut.is_visible():
                    await input_rut.click()
                    await input_rut.fill(rut)
                    await self.delay(0.5, 0.2)
                    
                    # Buscar y hacer clic en botón de consulta
                    submit_btn = page.locator(SCRAPING.BUTTON).first
                    if await submit_btn.is_visible():
                        await submit_btn.click()
                        await asyncio.sleep(SCRAPING.WAIT)
                
                #Validacion de Captcha
                if await self.detectar_iframe_captcha(page, hilo_id):
                    # Resolver CAPTCHA y obtener datos
                    status_resolve_captcha = await self.resolver_captcha(page, hilo_id)
                    resultado, estado = await self.buscar_caja_afiliada(page, rut, hilo_id) if status_resolve_captcha else (None, None)
                    
                    # Enviar a SOAP si hay resultado
                    if resultado:
                        await enviar_soap_ccaf(rut, resultado, hilo_id)
                        return resultado, estado
                else:
                    # Obtener datos
                    resultado, estado = await self.buscar_caja_afiliada(page, rut, hilo_id)
                    
                    # Enviar a SOAP si hay resultado
                    if resultado:
                        await enviar_soap_ccaf(rut, resultado, hilo_id)
                        return resultado, estado
                
                return None, "error"
                
            except ScraperException as e:
                raise ScraperException("Error en el proceso de scraping web", rut, hilo_id) from e
            finally:
                if page:
                    await page.close()
                if context:
                    await context.close()
                if browser:
                    await browser.close()
                await self.close_session()
