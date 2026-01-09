"""
Scraper para consulta de Empresa en Un Día.

Realiza scraping asíncrono con resolución de CAPTCHA para obtener
información de actuaciones en el registro de empresas.
"""
import asyncio
from typing import Any

from playwright.async_api import (
    async_playwright,
    Page
)

from core.logging_config import get_logger, AsyncPrintLock
from core.exceptions import ScraperException
from services.captcha import BaseCaptchaSolver, CaptchaConfig
#from services.soap_async import obtener_proxy_soap
from .config import SCRAPING

logger = get_logger(__name__)

class EmpresaUnDiaScraper(BaseCaptchaSolver):
    """Scraper para consulta de Empresa en Un Día."""
    
    def __init__(self, config: CaptchaConfig | None = None):
        super().__init__(config)
    
    async def buscar_actuaciones(
        self, 
        page: Page, 
        rut: str, 
        hilo_id: int
    ) -> tuple[dict[str, Any] | None, str | None]:
        """
        Extrae información de actuaciones desde la página.
        
        Args:
            page: Página de Playwright
            rut: RUT a consultar
            hilo_id: ID del hilo para logging
            
        Returns:
            Tupla (resultado_dict, estado)
        """
        try:
            # Esperar a que cargue la respuesta
            await asyncio.sleep(2)
            
            # Buscar tabla de resultados
            tabla = page.locator(SCRAPING.INFO).first
            
            if await tabla.is_visible(timeout=5000):
                # Extraer filas
                filas = await tabla.locator("tr").all()
                
                actuaciones = []
                for i, fila in enumerate(filas):
                    
                    celdas = await fila.locator("td").all()
                    if len(celdas) >= 3:
                        actuacion = {
                            "fecha": await celdas[0].inner_text() if len(celdas) > 0 else "",
                            "tipo": await celdas[1].inner_text() if len(celdas) > 1 else "",
                            "descripcion": await celdas[2].inner_text() if len(celdas) > 2 else "",
                        }
                        actuaciones.append(actuacion)
                
                if actuaciones:
                    await AsyncPrintLock.print(
                        f"✓ Encontradas {len(actuaciones)} actuaciones para RUT {rut}", 
                        hilo_id
                    )
                    return {
                        "rut": rut,
                        "actuaciones": actuaciones,
                        "total": len(actuaciones)
                    }, "encontrado"
                
                await AsyncPrintLock.print(f"No se encontraron actuaciones para RUT {rut}", hilo_id)
                return {"rut": rut, "actuaciones": [], "total": 0}, "no_encontrado"
            
            # Buscar mensaje de no encontrado
            no_result = page.locator("[class*='no-result'], [class*='empty'], :has-text('No se encontr')").first
            if await no_result.is_visible(timeout=2000):
                await AsyncPrintLock.print(f"RUT {rut}: Sin actuaciones registradas", hilo_id)
                return {"rut": rut, "actuaciones": [], "total": 0}, "no_encontrado"
            
            return None, "error"
        
        except ScraperException("Error en búsqueda", rut, hilo_id) as e:
            raise e
    
    async def ejecutar(
        self, 
        rut: str, 
        hilo_id: int, 
        num_hilos: int,
        usar_proxy: bool = True
    ) -> tuple[dict[str, Any] | None, str | None]:
        """
        Ejecuta el scraping completo de Empresa en Un Día.
        
        Args:
            rut: RUT a consultar
            hilo_id: ID del hilo
            num_hilos: Número total de hilos
            usar_proxy: Si usar proxy
            
        Returns:
            Tupla (resultado_dict, estado)
        """
        
        await AsyncPrintLock.print(f"Iniciando consulta Empresa en Un Día para RUT {rut}", hilo_id)

        async with async_playwright() as p:
            browser = None
            context = None
            page = None
            
            try:
                page, browser, context = await SCRAPING.launch_browser(p, num_hilos, hilo_id, usar_proxy)
                
                # Navegar a la página
                await page.goto(SCRAPING.URL, wait_until="load")
                await asyncio.sleep(2)
                
                # Bucle infinito hasta que se muestre el input de entrada
                is_visible_input = False
                while not is_visible_input:
                    
                    select_tipo_registro = page.locator("select#ddlTipoRegistro")
                    select_tipo_busqueda = page.locator("select#ddlTipoBusqueda")
                    
                    await select_tipo_registro.select_option("1")
                    await select_tipo_busqueda.select_option("1")
                    
                    # Llenar formulario
                    input_rut = page.locator(SCRAPING.INPUT).first
                    if not await input_rut.is_visible():
                        await page.reload(wait_until="networkidle")
                        continue
                    
                    is_visible_input = True
                    
                    await input_rut.fill(rut)
                    await self.delay(0.5, 0.2)
                
                if await self.detectar_iframe_captcha(page, hilo_id):
                    status_resolve_captcha = await self.resolver_captcha(page, hilo_id)
                    
                    if status_resolve_captcha:
                        btn_rut = page.locator(SCRAPING.BUTTON).first
                        await btn_rut.click()
                        
                    await page.wait_for_load_state(state="load")
                    
                    resultado, estado = await self.buscar_actuaciones(page, rut, hilo_id)
                    
                    if resultado:
                        return resultado, estado
                else:
                    btn_rut = page.locator(SCRAPING.BUTTON).first
                    await btn_rut.click()
                        
                    await page.wait_for_load_state(state="load")
                    
                    resultado, estado = await self.buscar_actuaciones(page, rut, hilo_id)
                    
                    if resultado:
                        return resultado, estado
                
                return None, "estado"
                
            except ScraperException("Error en ejecución", rut, hilo_id) as e:
                raise e
            finally:
                if page:
                    await page.close()
                if context:
                    await context.close()
                if browser:
                    await browser.close()
                await self.close_session()
