"""
Scraper para consulta de Cajas de Compensación (CCAF).

Realiza scraping asíncrono con resolución de CAPTCHA para determinar
afiliación a cajas de compensación.
"""
import asyncio
from playwright.async_api import (
    async_playwright,
    Page,
    TimeoutError as PlaywrightTimeoutError
)
from core.logging_config import get_logger, AsyncPrintLock
from services.captcha import BaseCaptchaSolver, CaptchaConfig
from services.soap_async import enviar_soap_ccaf
from .config import SCRAPING

logger = get_logger(__name__)

class NICScraper(BaseCaptchaSolver):
    """Scraper para consulta de NIC."""
    
    def __init__(self, config: CaptchaConfig | None = None):
        super().__init__(config)
    
    async def buscar_datos_dominio(
        self, 
        page: Page, 
        dominio: str, 
        hilo_id: int
    ) -> tuple[dict[str, str] | None, str | None]:
        """
        Analiza la página para determinar información de dominios.
        
        Args:
            page: Página de Playwright
            dominio: Dominio consultado
            hilo_id: ID del hilo para logging
            
        Returns:
            Tupla (flags_dict, estado)
        """
        
        dom_info: dict = {}
        
        try:
            await asyncio.sleep(2)
            
            # Buscar contenedor de resultados
            resultado_container = page.locator(SCRAPING.INFO)
            
            if await resultado_container.is_visible():
                rows_select = resultado_container.locator("tbody tr")
                if not await rows_select.all():
                    return self.flags.copy(), "no_inscrito"
                
                
            dom_get = resultado_container.locator("a").first
            
            if not await dom_get.count() > 0:
                return None, None
            
            await dom_get.click()
            await page.wait_for_load_state("load")
                
            rows_select = page.locator("//*[@id='box-tablaresultados']")
            
            if not await rows_select.is_visible():
                return None, None
            
            rows = rows_select.locator("xpath=.//tr")
            count_rows = await rows.count()
            list_rows = await rows.all()
            
            list_data = []
            data_type = None
            
            if count_rows > 0:
                for row in list_rows:
                    
                    data_type_selector = row.locator("xpath=.//b")
                    if await data_type_selector.count() > 0:
                        data_type = await data_type_selector.inner_text()
                        data_type = data_type.split(":")[0]
                        
                    content = row.locator("xpath=.//div[2]/*")
                    
                    if await content.count() > 0:
                        list_content = await content.all_text_contents()
                        list_data.extend(d.strip() for d in list_content)
                    else:
                        data = row.locator("xpath=.//div[2]")
                        if await data.count() > 0:
                            text = await data.inner_text()
                            list_data.append(text)

                    if data_type and list_data:
                        dom_info[data_type] = list_data[0]
                    
                    list_data.clear()
                    data_type = None
                
                await AsyncPrintLock.print(f"\n=== RESULTADO NIC PARA DOMINIO {dominio} ===", hilo_id)
                for k, v in dom_info.items():
                    await AsyncPrintLock.print(f"{k}: {v}", hilo_id)
                return dom_info.copy(), "inscrito"
            
            # Si no hay contenedor visible
            await AsyncPrintLock.print(f"No se encontró contenedor de resultados", hilo_id)
            return None, None
            
        except PlaywrightTimeoutError as e:
            await AsyncPrintLock.print(f"Timeout buscando resultados NIC", hilo_id)
            raise e
        except Exception as e:
            await AsyncPrintLock.print(f"Error en búsqueda NIC: {e}", hilo_id)
            raise e
    
    async def ejecutar(
        self, 
        dominio: str, 
        hilo_id: int,
        num_hilos: int,
        usar_proxy: bool = True
    ) -> tuple[dict[str, str], str | None]:
        """
        Ejecuta el scraping completo de NIC.
        
        Args:
            dominio: Dominio a consultar
            hilo_id: ID del hilo
            num_hilos: Número total de hilos
            usar_proxy: Si usar proxy
            
        Returns:
            Tupla (flags_dict, estado)
        """
        
        await AsyncPrintLock.print(f"Iniciando consulta NIC para dominio {dominio}", hilo_id)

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
                    await input_rut.fill(dominio)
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
                    resultado, estado = await self.buscar_datos_dominio(page, dominio, hilo_id) if status_resolve_captcha else (None, None)
                    
                    # Enviar a SOAP si hay resultado
                    if resultado:
                        # await enviar_soap_ccaf(dominio, resultado, hilo_id)
                        return resultado, estado
                else:
                    # Obtener datos
                    resultado, estado = await self.buscar_datos_dominio(page, dominio, hilo_id)
                    
                    # Enviar a SOAP si hay resultado
                    if resultado:
                        # await enviar_soap_ccaf(dominio, resultado, hilo_id)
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
