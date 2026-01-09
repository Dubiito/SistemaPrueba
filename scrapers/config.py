from dataclasses import dataclass, field
from core.config import settings
from playwright.async_api import (
    Playwright, 
    Page,
    Browser, 
    BrowserContext
)
from services.proxy import ProxyManager
import math
import random

@dataclass
class WindowPosition:
    """Calcula posiciones de ventana para múltiples navegadores."""
    num_hilos: int
    pantalla_ancho: int = 1920
    pantalla_alto: int = 1080
    
    def get_position(self, hilo_id: int) -> tuple[int, int, int, int]:
        """
        Calcula la posición de ventana para un hilo específico.
        
        Returns:
            Tupla (x, y, width, height) para el hilo dado.
        """
        cols = math.ceil(math.sqrt(self.num_hilos))
        rows = math.ceil(self.num_hilos / cols)
        
        width = self.pantalla_ancho // cols
        height = self.pantalla_alto // rows
        
        col = hilo_id % cols
        row = hilo_id // cols
        
        x = col * width
        y = row * height
        
        return x, y, width, height

@dataclass
class ScrapingSettings:
    """Configuración de tareas de scraping web con playwright."""
    
    URL: str = settings.json.get_config_events("action", "goto", "url")
    """URL de la página."""
    INPUT: str = settings.json.get_config_events("action", "fill", "selector")
    """Selector del elemento de campo de texto."""
    BUTTON: str = settings.json.get_config_events("action", "click", "selector")
    """Selector del elemento de botón consulta."""
    INFO: str = settings.json.get_config_events("action", "get_text", "selector")
    """Selector del elemento que contiene la información."""
    WAIT: int = settings.json.get_config_events("action", "wait", "seconds")
    """Tiempo de espera general."""
    PROXY: ProxyManager = field(default_factory=ProxyManager)
    """Instancia de manejo de proxys."""
    
    async def launch_browser(self, p: Playwright, num_hilos: int, hilo_id: int, using_proxy: bool) -> tuple[Page, Browser, BrowserContext]:
        """
        Lanzar un navegador con playwright
        
        :param p: Instancia playwright
        :type p: Playwright
        :param hilo_id: Número de hilo actual
        :type hilo_id: int
        :param using_proxy: Usar o no usar proxies
        :type using_proxy: bool
        :return: Retorna una tupla de instancias del navegador configurado
        :rtype: tuple[Page, Browser, BrowserContext]
        """
        
        user_agents = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0"
        ]
        
        self.PROXY.port = 8080 + hilo_id
        windows_pos = WindowPosition(num_hilos)
        x, y, width, height = windows_pos.get_position(hilo_id)
        
        proxy_config = await self.PROXY.get_random_proxy() if using_proxy else None
        
        # Elige aleatoriamente un agente
        user_agent = random.choice(user_agents)
            
        # Define los argumentos que tendrá el navegador
        launch_args = {
            "headless": False,
            "args": [
                f"--window-position={x},{y}",
                f"--window-size={width},{height}"
            ]
        }
        
        launch_args["args"].extend(settings.json.args_browser)
        
        if proxy_config:
            launch_args["proxy"] = proxy_config
        
        # Lanza un navegador en específico
        match settings.json.browser_launch:
            case "chrome":
                browser = await p.chromium.launch(**launch_args)
            case _:
                raise TypeError("Argumento no válido para navegador")
        
        context = await browser.new_context(
                    viewport={"width": width - 20, "height": height - 100},
                    user_agent=user_agent,
                    color_scheme="light"
                )
        
        page = await context.new_page()
        
        # Inserta script anti-bots
        await page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
            Object.defineProperty(navigator, 'languages', { get: () => ['es-CL', 'es', 'en'] });
            window.chrome = { runtime: {} };
        """)
        
        return (page, browser, context)

# Instancia global para acceso rápido
SCRAPING = ScrapingSettings()