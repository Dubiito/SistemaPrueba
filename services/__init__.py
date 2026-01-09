"""
Módulo Services - Servicios compartidos del sistema.

Contiene servicios para:
- Ollama (LLM)
- SOAP (sync y async)
- Proxies
- Colas de tareas
- Procesamiento de texto
- Resolución de CAPTCHA
- Extracción de texto
- Prompts legales
- Escáner del Diario Oficial
"""
from .soap_async import (
    enviar_soap_afp,
    enviar_soap_ccaf,
    AsyncSoapClient,
    get_async_soap_client,
)
from .proxy import ProxyManager
from .captcha import BaseCaptchaSolver, CaptchaConfig
from core.exceptions import ProxyException, CaptchaException, SOAPException

__all__ = [
    # SOAP sync
    "SOAPService", 
    "get_soap_service",
    # SOAP async
    "enviar_soap_afp",
    "enviar_soap_ccaf",
    "AsyncSoapClient",
    "get_async_soap_client",
    # Proxy
    "ProxyManager",
    # Text
    "TextProcessor",
    "get_text_processor",
    # CAPTCHA
    "BaseCaptchaSolver",
    "CaptchaConfig",
    # Exceptions
    "ProxyException",
    "CaptchaException",
    "SOAPException"
]
