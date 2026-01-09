"""
Gestión unificada de proxies.

Proporciona managers para obtener y gestionar proxies de forma thread-safe.
"""
import json
import os
import platform
import threading
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
import aiohttp
from dataclasses import dataclass, field
from core.exceptions import ProxyException

from core.logging_config import get_logger

logger = get_logger(__name__)

@dataclass
class ProxyManagerSettings:
    
    # Configuración global
    HOSTNAME: str = platform.node()
    SESSION_TIMEOUT = aiohttp.ClientTimeout(total=10)

    HEADERS: dict = field(default_factory=lambda: {
        "Accept": "*/*",
        "User-Agent": f"SOAP {platform.node()} v2.0.0",
        "Content-Type": "text/xml; charset=utf-8"
    })

    # URLs de servicios SOAP
    SOAP_PROXY_URL: str = "http://saw-prod-info-ws/sawinforawprcws.asmx?op=pe_rawprc_cola_tpa_inp_exec_cns"
    
    PAYLOAD: str = '''<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" 
               xmlns:xsd="http://www.w3.org/2001/XMLSchema" 
               xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <pe_rawprc_cola_tpa_inp_exec_cns xmlns="http://cloudservicios.cl/webservices/">
      <as_tipoarg>RANDPROXY</as_tipoarg>
      <as_xmlparam>&lt;par&gt;&lt;p req=&quot;{}:{}&quot;/&gt;&lt;/par&gt;</as_xmlparam>
      <ai_trxserv>1</ai_trxserv>
      <ab_async>1</ab_async>
    </pe_rawprc_cola_tpa_inp_exec_cns>
  </soap:Body>
</soap:Envelope>'''


class ProxyManager(ProxyManagerSettings):
    """
    Gestor básico de proxies.
    
    Carga proxies desde un archivo o servicio SOAP y permite obtenerlos de forma aleatoria.
    """
    
    def __init__(self, proxies_file_path: str | None = None):
        super().__init__()
        self.proxies_file_path = self._find_proxies_file(proxies_file_path) if proxies_file_path else None
        self._port: int | None = None
        self.proxies: list[dict] = []
        self.failed_proxies: dict[str, datetime] = {}
        self.lock = threading.Lock()
    
    @property
    def port(self) -> int:
        """Puerto de proxy."""
        return self._port
    
    @port.setter
    def port(self, port: int) -> None:
        self._port = port
    
    def _find_proxies_file(self, filename: str) -> str:
        """Busca el archivo de proxies en ubicaciones comunes."""
        search_paths = [
            filename,
            os.path.join(os.getcwd(), filename),
            os.path.join(os.path.dirname(__file__), filename),
            os.path.join(os.path.dirname(__file__), "..", filename),
            os.path.join(os.path.dirname(__file__), "..", "controllers", filename),
        ]
        
        for path in search_paths:
            if path and os.path.exists(path):
                logger.debug(f"Archivo de proxies encontrado: {path}")
                return path
        
        logger.warning(f"Archivo de proxies no encontrado: {filename}")
        return filename
    
    async def _get_proxies_soap(self, session: aiohttp.ClientSession | None = None):
        """
        Obtiene un nuevo proxy desde el servicio SOAP.
        
        Args:
            port: Puerto para la solicitud de proxy
            session: sesión aiohttp opcional
        
        Returns:
            Dict con server, username y password del proxy, o None si falla
        """
        
        close_connection = False
        if session is None:
            session = aiohttp.ClientSession(timeout=self.SESSION_TIMEOUT)
            close_connection = True
            
        try:
            async with session.post(
                self.SOAP_PROXY_URL,
                data=self.PAYLOAD.format(self.HOSTNAME, self.port).encode('utf-8'),
                headers=self.HEADERS
            ) as response:
                response.raise_for_status()
                text = await response.text()
                
                root = ET.fromstring(text)
                msg_element = root.find(".//{http://cloudservicios.cl/webservices/}output")
                
                if msg_element is None:
                    raise ProxyException("No se encontró 'output' en la respuesta SOAP")
                
                msg = msg_element.text
                if not msg:
                    raise ProxyException("Contenido de 'output' vacío")
                
                subroot = ET.fromstring(msg)
                pnode = subroot.find('p')
                
                if pnode is None:
                    raise ProxyException("No se encontró el nodo <p> en la respuesta XML")
                
                addr = pnode.get("addr")
                usr = pnode.get("usr")
                psw = pnode.get("psw")
                
                if not addr:
                    raise ProxyException("Proxy address vacío")
                
                logger.info(f"[+] Proxy recibido: {addr} (auth: {'sí' if usr else 'no'})")
            
                return {
                    "server": addr,
                    "username": usr or "",
                    "password": psw or ""
                }
                
        except ProxyException as e:
            raise e
        finally:
            if close_connection:
                await session.close()
    
    async def _load_proxies(self) -> None:
        """Carga los proxies."""
        try:
            if not self.proxies_file_path:
                dict_soap: dict = await self._get_proxies_soap()
                if dict_soap:
                    self.proxies.append(dict_soap)
            else:
                if os.path.exists(self.proxies_file_path):
                    with open(self.proxies_file_path, 'r', encoding='utf-8') as file:
                        data = json.load(file)
                        self.proxies = data if isinstance(data, list) else data.get('proxies', [])
                        logger.info(f"Cargados {len(self.proxies)} proxies desde archivo")
        except ProxyException as e:
            raise ProxyException("Error cargando proxies") from e
    
    async def get_random_proxy(self) -> dict:
        """
        Obtiene un proxy aleatorio que no haya fallado recientemente.
        
        Returns:
            Diccionario con configuración del proxy para Playwright.
        """
        import random
        
        if not self.proxies:
            await self._load_proxies()
        
        with self.lock:
            # Limpiar proxies fallidos antiguos (más de 5 minutos)
            now = datetime.now()
            self.failed_proxies = {
                k: v for k, v in self.failed_proxies.items()
                if now - v < timedelta(minutes=5)
            }
            
            # Filtrar proxies disponibles
            available = [
                p for p in self.proxies
                if p.get('proxy', p.get('server', '')) not in self.failed_proxies
            ]
            
            if not available:
                available = self.proxies
            
            if not available:
                return None
            
            proxy = random.choice(available)
            return await self._format_proxy(proxy)
    
    async def _format_proxy(self, proxy_data: dict | str) -> dict:
        """Formatea proxy al formato de Playwright."""
        if isinstance(proxy_data, str):
            return self._parse_proxy_string(proxy_data)
        
        # Ya es un dict, verificar formato
        if 'server' in proxy_data:
            return proxy_data
        
        if 'proxy' in proxy_data:
            return self._parse_proxy_string(proxy_data['proxy'])
        
        return proxy_data
    
    async def _parse_proxy_string(self, proxy_string: str) -> dict:
        """Convierte string de proxy a objeto para Playwright."""
        if not proxy_string:
            return {}
        
        try:
            if '@' in proxy_string:
                auth_part, server_part = proxy_string.split('@')
                username, password = auth_part.split(':', 1) if ':' in auth_part else (auth_part, None)
                
                if not server_part.startswith(('http://', 'https://')):
                    server = f"http://{server_part}"
                else:
                    server = server_part
            else:
                username, password = None, None
                if not proxy_string.startswith(('http://', 'https://')):
                    server = f"http://{proxy_string}"
                else:
                    server = proxy_string
            
            result = {"server": server}
            if username:
                result["username"] = username
            if password:
                result["password"] = password
            
            return result
        except Exception as e:
            logger.error(f"Error parseando proxy string: {e}")
            return {}
    
    async def mark_failed(self, proxy_obj: dict) -> None:
        """Marca un proxy como fallido."""
        if not proxy_obj:
            return
        
        server = proxy_obj.get('server', '')
        with self.lock:
            self.failed_proxies[server] = datetime.now()
            logger.info(f"Proxy marcado como fallido: {server}")
            
    async def close(self):
        async with self.lock:
            self.proxies.clear()
            self.failed_proxies.clear()
            self.close()
