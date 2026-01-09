"""
Scraper para consulta de AFP/AFC.

Realiza scraping asíncrono con resolución de CAPTCHA para obtener
información de afiliación a AFP y AFC.
"""
import asyncio
import re

from typing import Any
from playwright.async_api import (
    async_playwright,
    Page,
    TimeoutError as PlaywrightTimeoutError
)

from core.logging_config import get_logger, AsyncPrintLock
from services.captcha import BaseCaptchaSolver, CaptchaConfig
from services.soap_async import enviar_soap_afp
from .config import SCRAPING

logger = get_logger(__name__)

class AFPScraper(BaseCaptchaSolver):
    """Scraper para consulta de AFP."""
    
    def __init__(self, config: CaptchaConfig | None = None):
        super().__init__(config)
    
    async def buscar_afp_afiliada(
        self, 
        page: Page, 
        rut: str, 
        hilo_id: int
    ) -> tuple[dict[str, Any] | None, str | None]:
        """
        Extrae información de AFP y AFC desde la página.
        
        Args:
            page: Página de Playwright
            rut: RUT a consultar
            hilo_id: ID del hilo para logging
            
        Returns:
            Tupla (resultado_dict, estado)
        """
        try:
            await page.wait_for_selector(SCRAPING.INFO, state='attached')
            bloques = await page.query_selector_all(SCRAPING.INFO)
            
            if not bloques:
                raise Exception("No se encontraron bloques de presentación")
            
            texto_afp = ""
            texto_afc = ""
            
            if len(bloques) >= 1:
                p1 = await bloques[0].query_selector("p")
                if p1:
                    texto_afp = await p1.inner_text()
            
            if len(bloques) >= 2:
                p2 = await bloques[1].query_selector("p")
                if p2:
                    texto_afc = await p2.inner_text()
            
            await AsyncPrintLock.print(f"Texto AFP: {repr(texto_afp)[:100]}...", hilo_id)
            await AsyncPrintLock.print(f"Texto AFC: {repr(texto_afc)[:100]}...", hilo_id)
            
            # Extraer datos AFP
            nombre = None
            rut_extraido = rut
            afp_afiliado = 0
            afp_nombre = None
            fecha_afiliacion_afp = None
            fecha_actualizacion_afp = None
            
            if texto_afp:
                # Extraer nombre
                nombre_match = re.search(r'señor\(a\)\s+([A-ZÁÉÍÓÚÜÑ\s]+?),\s*RUT', texto_afp)
                nombre = nombre_match.group(1).strip() if nombre_match else None
                
                # Extraer RUT
                rut_match = re.search(r'RUT\s*N°\s*(\d{1,8}-[\dkK])', texto_afp)
                rut_extraido = rut_match.group(1) if rut_match else rut
                
                # Extraer AFP
                afp_match = re.search(
                    r'(?<!no\s)se encuentra incorporado\(a\) a (AFP\s+[A-ZÁÉÍÓÚÜÑ\s]+?)(?:, con fecha\s+(.*?))?\.',
                    texto_afp, re.IGNORECASE
                )
                if afp_match:
                    afp_afiliado = 1
                    afp_nombre = afp_match.group(1).strip()
                    fecha_afiliacion_afp = afp_match.group(2) if afp_match.lastindex and afp_match.lastindex >= 2 else None
                
                # Fecha actualización AFP
                upd_afp = re.search(
                    r'información.*?AFP.*?actualizada al.*?(\w+\s+de\s+\w+\s+de\s+\d{4}|\w+\s+de\s+\d{4})',
                    texto_afp, re.IGNORECASE
                )
                if upd_afp:
                    fecha_actualizacion_afp = upd_afp.group(1)
            
            # Extraer datos AFC
            afc_afiliado = 0
            afc_nombre = None
            fecha_afiliacion_afc = None
            fecha_actualizacion_afc = None
            
            if texto_afc:
                afc_match = re.search(
                    r'(?<!no\s)se encuentra incorporado\(a\) a la AFC(?: con fecha\s+(.*?))?\.',
                    texto_afc, re.IGNORECASE
                )
                if afc_match:
                    afc_afiliado = 1
                    afc_nombre = "AFC Chile"
                    fecha_afiliacion_afc = afc_match.group(1) if afc_match.lastindex and afc_match.lastindex >= 1 else None
                
                upd_afc = re.search(
                    r'información.*?AFC.*?actualizada al.*?(\w+\s+de\s+\w+\s+de\s+\d{4}|\w+\s+de\s+\d{4})',
                    texto_afc, re.IGNORECASE
                )
                if upd_afc:
                    fecha_actualizacion_afc = upd_afc.group(1)
            
            resultado = {
                'rut': rut_extraido,
                'nombre': nombre,
                'afp': {
                    'nombre': afp_nombre,
                    'afiliado': afp_afiliado,
                    'fecha_afiliacion': fecha_afiliacion_afp
                },
                'afc': {
                    'nombre': afc_nombre,
                    'afiliado': afc_afiliado,
                    'fecha_afiliacion': fecha_afiliacion_afc
                },
                'fechas_actualizacion': {
                    'afp': fecha_actualizacion_afp or "No encontrada",
                    'afc': fecha_actualizacion_afc or "No encontrada"
                }
            }
            
            # Log resultado
            await AsyncPrintLock.print(f"\n=== RESULTADO PARA RUT {rut_extraido} ===", hilo_id)
            await AsyncPrintLock.print(f"Nombre: {nombre}", hilo_id)
            await AsyncPrintLock.print(
                f"AFP: {'Afiliado a ' + afp_nombre if afp_afiliado else 'No afiliado'}", 
                hilo_id
            )
            await AsyncPrintLock.print(
                f"AFC: {'Afiliado' if afc_afiliado else 'No afiliado'}", 
                hilo_id
            )
            await AsyncPrintLock.print("=" * 50, hilo_id)
            
            estado = "afiliado" if afp_afiliado or afc_afiliado else "no_afiliado"
            return resultado, estado
        
        except PlaywrightTimeoutError as e:
            await AsyncPrintLock.print(f"Timeout: No se cargó contenido para RUT {rut}", hilo_id)
            raise e
        except Exception as e:
            await AsyncPrintLock.print(f"Error en extracción para RUT {rut}: {e}", hilo_id)
            raise e
    
    async def ejecutar(
        self, 
        rut: str, 
        hilo_id: int, 
        num_hilos: int,
        usar_proxy: bool = True
    ) -> tuple[dict[str, Any] | None, str | None]:
        """
        Ejecuta el scraping completo de AFP.
        
        Args:
            rut: RUT a consultar
            hilo_id: ID del hilo
            num_hilos: Número total de hilos
            usar_proxy: Si usar proxy
            
        Returns:
            Tupla (resultado_dict, estado)
        """
        
        await AsyncPrintLock.print(f"Iniciando consulta CCAF para RUT {rut}", hilo_id)
        
        # Incializa el navegador con PlayWright para empezar Web Scraping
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
                    await input_rut.fill(rut)
                    await self.delay(0.5, 0.2)
                    
                    # Enviar formulario
                    submit_btn = page.locator(SCRAPING.BUTTON).first
                    if await submit_btn.is_visible():
                        await submit_btn.click()
                        await self.delay(0.5, 0.2)
                
                
                #Validacion de Captcha
                if await self.detectar_iframe_captcha(page, hilo_id):
                    # Resolver CAPTCHA y obtener datos
                    status_resolve_captcha = await self.resolver_captcha(page, hilo_id)
                    resultado, estado = await self.buscar_afp_afiliada(page, rut, hilo_id) if status_resolve_captcha else None, "error"
                    # Enviar a SOAP si hay resultado
                    if resultado:
                        await enviar_soap_afp(rut, resultado, hilo_id)
                        return resultado, estado
                else:
                    # Obtener datos
                    resultado, estado = await self.buscar_afp_afiliada(page, rut, hilo_id)
                    
                    # Enviar a SOAP si hay resultado
                    if resultado:
                        await enviar_soap_afp(rut, resultado, hilo_id)
                        return resultado, estado
                
                return None, "error"
                
            except Exception as e:
                raise e
            finally:
                if page:
                    await page.close()
                if context:
                    await context.close()
                if browser:
                    await browser.close()
                await self.close_session()
