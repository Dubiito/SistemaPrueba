"""
Servicio SOAP asíncrono.

Proporciona funciones para enviar datos mediante SOAP de forma asíncrona.
Incluye funciones para AFP, CCAF y obtención de proxies.
"""
import platform
from datetime import datetime
from typing import Any, Dict, Optional

import aiohttp

from core.logging_config import get_logger, AsyncPrintLock
from core.exceptions import SOAPException

logger = get_logger(__name__)

# Configuración global
HOSTNAME = platform.node()
SOAP_TIMEOUT = aiohttp.ClientTimeout(total=30)

HEADERS = {
    "Accept": "*/*",
    "User-Agent": f"SOAP {HOSTNAME} v2.0.0",
    "Content-Type": "text/xml; charset=utf-8"
}

# URLs de servicios SOAP
SOAP_EXTRAC_URL = "http://saw-prod-info-ws/sawinfoextracws.asmx"


async def enviar_soap_afp(
    rut: str,
    respuesta: Dict[str, Any],
    hilo_id: Optional[int] = None,
    session: Optional[aiohttp.ClientSession] = None
) -> bool:
    """
    Envía datos de afiliación AFP/AFC mediante SOAP asíncrono.
    
    Args:
        rut: RUT del usuario (ej. "12.345.678-9")
        respuesta: dict con datos de AFP/AFC
        hilo_id: opcional, para logs en entornos multihilo
        session: sesión aiohttp opcional para reutilizar
    
    Returns:
        True si la solicitud fue exitosa, False en caso contrario
    """
    fch_verificacion = datetime.now().strftime("%Y%m%d")
    
    afp_info = respuesta.get('afp', {})
    afc_info = respuesta.get('afc', {})

    body = f"""<?xml version="1.0" encoding="utf-8"?>
<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:web="http://cloudservicios.cl/webservices/">
  <soapenv:Header/>
  <soapenv:Body>
    <web:pe_infoext_insert_extrac>
      <web:an_idcns>0</web:an_idcns>
      <web:as_canal>externo</web:as_canal>
      <web:ax_extrac>
        &lt;root&gt;&lt;d trxcns="trx.llm.dof.afp" tipoarg="afp" trxctx=""
        xmlext="&amp;lt;extrac tipcns=&amp;quot;trx.llm.dof.afp&amp;quot;&amp;gt;
        &amp;lt;d tipocns=&amp;quot;DOF.afp.SCAN&amp;quot;
        fch_ext=&amp;quot;{fch_verificacion}&amp;quot;
        rut=&amp;quot;{rut}&amp;quot;
        nombre=&amp;quot;{respuesta.get("nombre", "")}&amp;quot;
        afp=&amp;quot;{afp_info.get("nombre", "")}&amp;quot;
        fch_afp=&amp;quot;{afp_info.get("fecha_afiliacion", "")}&amp;quot;
        ind_afc=&amp;quot;{afc_info.get("afiliado", 0)}&amp;quot;
        fch_afc=&amp;quot;{afc_info.get("fecha_afiliacion", "")}&amp;quot;&amp;gt;
        &amp;lt;/d&amp;gt;
        &amp;lt;/extrac&amp;gt;"/&gt;&lt;/root&gt;
      </web:ax_extrac>
    </web:pe_infoext_insert_extrac>
  </soapenv:Body>
</soapenv:Envelope>"""

    close_session = False
    if session is None:
        session = aiohttp.ClientSession(timeout=SOAP_TIMEOUT)
        close_session = True
    
    try:
        async with session.post(
            SOAP_EXTRAC_URL,
            data=body.encode('utf-8'),
            headers=HEADERS
        ) as response:
            if response.status == 200:
                await AsyncPrintLock.print(
                    f"✅ SOAP AFP enviado exitosamente para RUT {rut}", 
                    hilo_id
                )
                return True
            else:
                text = await response.text()
                await AsyncPrintLock.print(
                    f"❌ Error SOAP AFP - Código: {response.status}\nRespuesta: {text[:500]}...", 
                    hilo_id
                )
                return False

    except SOAPException as e:
        raise SOAPException("Error en enviar SOAP AFP") from e
    finally:
        if close_session:
            await session.close()


async def enviar_soap_ccaf(
    rut: str,
    flags: Dict[str, str],
    hilo_id: Optional[int] = None,
    session: Optional[aiohttp.ClientSession] = None
) -> bool:
    """
    Envía datos de afiliación a CCAF mediante SOAP asíncrono.
    
    Args:
        rut: RUT del usuario
        flags: dict con indicadores de cajas (ind_andes, ind_araucana, etc.)
        hilo_id: opcional, para logs
        session: sesión aiohttp opcional
    
    Returns:
        True si fue exitoso, False en caso contrario
    """
    fch_verificacion = datetime.now().strftime("%Y%m%d")

    body = f"""<?xml version="1.0" encoding="utf-8"?>
<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:web="http://cloudservicios.cl/webservices/">
  <soapenv:Header/>
  <soapenv:Body>
    <web:pe_infoext_insert_extrac>
      <web:an_idcns>0</web:an_idcns>
      <web:as_canal>externo</web:as_canal>
      <web:ax_extrac>
        &lt;root&gt;&lt;d trxcns="trx.llm.dof.ccaf" tipoarg="ccaf" trxctx=""
        xmlext="&amp;lt;extrac tipcns=&amp;quot;trx.llm.dof.ccaf&amp;quot;&amp;gt;
        &amp;lt;d tipocns=&amp;quot;DOF.ccaf.SCAN&amp;quot;
        fch_ext=&amp;quot;{fch_verificacion}&amp;quot;
        rut=&amp;quot;{rut}&amp;quot;
        ind_andes=&amp;quot;{flags.get('ind_andes', '0')}&amp;quot;
        ind_araucana=&amp;quot;{flags.get('ind_araucana', '0')}&amp;quot;
        ind_heroes=&amp;quot;{flags.get('ind_heroes', '0')}&amp;quot;
        ind_18_sep=&amp;quot;{flags.get('ind_18_sep', '0')}&amp;quot;&amp;gt;
        &amp;lt;/d&amp;gt;
        &amp;lt;/extrac&amp;gt;"/&gt;&lt;/root&gt;
      </web:ax_extrac>
    </web:pe_infoext_insert_extrac>
  </soapenv:Body>
</soapenv:Envelope>"""

    close_session = False
    if session is None:
        session = aiohttp.ClientSession(timeout=SOAP_TIMEOUT)
        close_session = True

    try:
        async with session.post(
            SOAP_EXTRAC_URL,
            data=body.encode('utf-8'),
            headers=HEADERS
        ) as response:
            if response.status == 200:
                await AsyncPrintLock.print(
                    f"✅ SOAP CCAF enviado exitosamente para RUT {rut}", 
                    hilo_id
                )
                return True
            else:
                text = await response.text()
                await AsyncPrintLock.print(
                    f"❌ Error SOAP CCAF - Código: {response.status}", 
                    hilo_id
                )
                return False

    except Exception as e:
        await AsyncPrintLock.print(
            f"🌐 Error en SOAP CCAF para RUT {rut}: {e}", 
            hilo_id
        )
        return False
    finally:
        if close_session:
            await session.close()


class AsyncSoapClient:
    """
    Cliente SOAP reutilizable con sesión persistente.
    Ideal para múltiples llamadas consecutivas.
    """
    
    def __init__(self):
        self._session: Optional[aiohttp.ClientSession] = None
    
    async def __aenter__(self):
        self._session = aiohttp.ClientSession(timeout=SOAP_TIMEOUT)
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self._session:
            await self._session.close()
    
    async def enviar_afp(
        self, 
        rut: str, 
        respuesta: Dict[str, Any], 
        hilo_id: Optional[int] = None
    ) -> bool:
        """Envía SOAP para AFP."""
        return await enviar_soap_afp(rut, respuesta, hilo_id, self._session)
    
    async def enviar_ccaf(
        self, 
        rut: str, 
        flags: Dict[str, str], 
        hilo_id: Optional[int] = None
    ) -> bool:
        """Envía SOAP para CCAF."""
        return await enviar_soap_ccaf(rut, flags, hilo_id, self._session)


# Singleton para acceso global
_soap_client: Optional[AsyncSoapClient] = None


def get_async_soap_client() -> AsyncSoapClient:
    """Obtiene instancia singleton del cliente SOAP async."""
    global _soap_client
    if _soap_client is None:
        _soap_client = AsyncSoapClient()
    return _soap_client
