"""
Excepciones personalizadas del sistema.

Define una jerarquía de excepciones para mejor manejo de errores,
con soporte para logging, serialización y contexto detallado.

Jerarquía:
    AppException (base)
    ├── DatabaseException
    ├── ServiceException
    │   └── SOAPException
    ├── ValidationException
    ├── ConfigException
    ├── ProxyException
    ├── TimeoutException
    ├── CaptchaException
    ├── ProcessorException
    └── ScraperException
"""

from __future__ import annotations

import logging
import traceback
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)


# ==================== Mixins ====================

class RutContextMixin:
    """Mixin para excepciones que involucran procesamiento de RUTs."""
    
    rut: str | None = None
    hilo_id: int | None = None
    
    def _add_rut_context(self, rut: str | None, hilo_id: int | None) -> None:
        """Agrega contexto de RUT y hilo a los detalles."""
        self.rut = rut
        self.hilo_id = hilo_id
        if rut:
            self.details["rut"] = rut
        if hilo_id is not None:
            self.details["hilo_id"] = hilo_id


# ==================== Excepción Base ====================

class AppException(Exception):
    """
    Excepción base de la aplicación.
    
    Proporciona funcionalidad común para todas las excepciones:
    - Código de error identificable
    - Diccionario de detalles extensible
    - Timestamp automático
    - Serialización a dict/JSON
    - Logging automático opcional
    
    Attributes:
        message: Mensaje descriptivo del error
        code: Código único del tipo de error
        details: Información adicional del contexto
        timestamp: Momento en que ocurrió la excepción
        
    Example:
        >>> raise AppException("Error de conexión", code="CONN_001", details={"host": "localhost"})
    """
    
    def __init__(
        self, 
        message: str, 
        code: str | None = None,
        details: dict[str, Any] | None = None,
        log_error: bool = True
    ) -> None:
        self.message = message
        self.code = code or "APP_ERROR"
        self.details = details or {}
        self.timestamp = datetime.now()
        
        super().__init__(self.message)
        
        if log_error:
            self._log_exception()
    
    def _log_exception(self) -> None:
        """Registra la excepción en el logger."""
        logger.error(
            f"[{self.code}] {self.message}",
            extra={"details": self.details, "exception_type": self.__class__.__name__}
        )
    
    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(code={self.code!r}, message={self.message!r})"
    
    def __str__(self) -> str:
        base = f"[{self.code}] {self.message}"
        if self.details:
            details_str = ", ".join(f"{k}={v}" for k, v in self.details.items())
            return f"{base} ({details_str})"
        return base
    
    def to_dict(self) -> dict[str, Any]:
        """
        Convierte la excepción a diccionario para respuestas API.
        
        Returns:
            Diccionario con la información del error
        """
        return {
            "error": True,
            "code": self.code,
            "message": self.message,
            "details": self.details,
            "timestamp": self.timestamp.isoformat()
        }
    
    def with_traceback_info(self) -> dict[str, Any]:
        """
        Retorna diccionario con información de traceback incluida.
        Útil para debugging en desarrollo.
        """
        result = self.to_dict()
        result["traceback"] = traceback.format_exc()
        return result
    
    def add_detail(self, key: str, value: Any) -> AppException:
        """
        Agrega un detalle adicional (fluent interface).
        
        Args:
            key: Clave del detalle
            value: Valor del detalle
            
        Returns:
            Self para encadenamiento
        """
        self.details[key] = value
        return self


# ==================== Excepciones de Infraestructura ====================

class DatabaseException(AppException):
    """
    Excepción para errores de base de datos.
    
    Attributes:
        db_type: Tipo de base de datos (postgres, sqlserver, etc.)
        query: Query que causó el error (truncada por seguridad)
    """
    
    def __init__(
        self, 
        message: str, 
        db_type: str | None = None,
        query: str | None = None,
        **kwargs
    ) -> None:
        super().__init__(message, code="DATABASE_ERROR", **kwargs)
        self.db_type = db_type
        self.query = self._truncate_query(query) if query else None
        
        if db_type:
            self.details["db_type"] = db_type
        if self.query:
            self.details["query_preview"] = self.query
    
    @staticmethod
    def _truncate_query(query: str, max_length: int = 200) -> str:
        """Trunca query para evitar logs muy largos."""
        if len(query) > max_length:
            return query[:max_length] + "..."
        return query


class ConfigException(AppException):
    """
    Excepción para errores de configuración.
    
    Attributes:
        config_key: Clave de configuración con problema
        expected_type: Tipo esperado del valor
    """
    
    def __init__(
        self,
        message: str,
        config_key: str | None = None,
        expected_type: str | None = None,
        **kwargs
    ) -> None:
        super().__init__(message, code="CONFIG_ERROR", **kwargs)
        self.config_key = config_key
        self.expected_type = expected_type
        
        if config_key:
            self.details["config_key"] = config_key
        if expected_type:
            self.details["expected_type"] = expected_type


class TimeoutException(AppException):
    """
    Excepción para errores de timeout.
    
    Attributes:
        timeout_seconds: Tiempo de espera configurado
        operation: Operación que excedió el timeout
    """
    
    def __init__(
        self,
        message: str,
        timeout_seconds: float | None = None,
        operation: str | None = None,
        **kwargs
    ) -> None:
        super().__init__(message, code="TIMEOUT_ERROR", **kwargs)
        self.timeout_seconds = timeout_seconds
        self.operation = operation
        
        if timeout_seconds is not None:
            self.details["timeout_seconds"] = timeout_seconds
        if operation:
            self.details["operation"] = operation


# ==================== Excepciones de Servicios ====================

class ServiceException(AppException):
    """
    Excepción para errores de servicios externos.
    
    Attributes:
        service_name: Nombre del servicio que falló
        status_code: Código de estado HTTP si aplica
        response_body: Cuerpo de respuesta (truncado)
    """
    
    def __init__(
        self, 
        message: str,
        service_name: str | None = None,
        status_code: int | None = None,
        response_body: str | None = None,
        **kwargs
    ) -> None:
        super().__init__(message, code="SERVICE_ERROR", **kwargs)
        self.service_name = service_name
        self.status_code = status_code
        self.response_body = response_body
        
        if service_name:
            self.details["service"] = service_name
        if status_code is not None:
            self.details["status_code"] = status_code
        if response_body:
            self.details["response_preview"] = response_body[:500]


class SOAPException(ServiceException):
    """
    Excepción para errores de servicios SOAP.
    
    Attributes:
        fault_code: Código de fallo SOAP
        fault_string: Mensaje de fallo SOAP
    """
    
    def __init__(
        self, 
        message: str,
        fault_code: str | None = None,
        fault_string: str | None = None,
        **kwargs
    ) -> None:
        super().__init__(message, service_name="SOAP", **kwargs)
        self.code = "SOAP_ERROR"
        self.fault_code = fault_code
        self.fault_string = fault_string
        
        if fault_code:
            self.details["fault_code"] = fault_code
        if fault_string:
            self.details["fault_string"] = fault_string


class ProxyException(AppException):
    """
    Excepción para errores de proxy.
    
    Attributes:
        proxy_server: Servidor proxy que falló
        proxy_type: Tipo de proxy (HTTP, SOCKS5, etc.)
    """
    
    def __init__(
        self, 
        message: str, 
        proxy_server: str | None = None,
        proxy_type: str | None = None,
        **kwargs
    ) -> None:
        super().__init__(message, code="PROXY_ERROR", **kwargs)
        self.proxy_server = proxy_server
        self.proxy_type = proxy_type
        
        if proxy_server:
            self.details["proxy_server"] = proxy_server
        if proxy_type:
            self.details["proxy_type"] = proxy_type


class CaptchaException(AppException):
    """
    Excepción para errores relacionados con captchas.
    
    Attributes:
        captcha_type: Tipo de captcha (recaptcha, hcaptcha, etc.)
        site_key: Site key del captcha si está disponible
    """
    
    def __init__(
        self,
        message: str,
        captcha_type: str | None = None,
        site_key: str | None = None,
        **kwargs
    ) -> None:
        super().__init__(message, code="CAPTCHA_ERROR", **kwargs)
        self.captcha_type = captcha_type
        self.site_key = site_key
        
        if captcha_type:
            self.details["captcha_type"] = captcha_type
        if site_key:
            self.details["site_key"] = site_key


# ==================== Excepciones de Validación ====================

class ValidationException(AppException):
    """
    Excepción para errores de validación de datos.
    
    Attributes:
        field: Campo que falló la validación
        value: Valor inválido (sanitizado)
        constraint: Restricción que no se cumplió
    """
    
    def __init__(
        self, 
        message: str,
        field: str | None = None,
        value: Any = None,
        constraint: str | None = None,
        **kwargs
    ) -> None:
        super().__init__(message, code="VALIDATION_ERROR", **kwargs)
        self.field = field
        self.value = value
        self.constraint = constraint
        
        if field:
            self.details["field"] = field
        if value is not None:
            # Sanitizar valor para no exponer datos sensibles
            self.details["value_type"] = type(value).__name__
        if constraint:
            self.details["constraint"] = constraint


# ==================== Excepciones de Procesamiento ====================

class ProcessorException(RutContextMixin, AppException):
    """
    Excepción para errores de procesamiento de datos.
    
    Attributes:
        rut: RUT que se estaba procesando
        hilo_id: ID del hilo de ejecución
        step: Paso del proceso donde falló
    """
    
    def __init__(
        self, 
        message: str, 
        rut: str | None = None, 
        hilo_id: int | None = None,
        step: str | None = None,
        **kwargs
    ) -> None:
        super().__init__(message, code="PROCESSOR_ERROR", **kwargs)
        self._add_rut_context(rut, hilo_id)
        self.step = step
        
        if step:
            self.details["step"] = step


class ScraperException(RutContextMixin, AppException):
    """
    Excepción para errores de scraping web.
    
    Attributes:
        rut: RUT que se estaba procesando
        hilo_id: ID del hilo de ejecución
        url: URL que causó el error
        selector: Selector CSS/XPath que falló
    """
    
    def __init__(
        self, 
        message: str, 
        rut: str | None = None, 
        hilo_id: int | None = None,
        url: str | None = None,
        selector: str | None = None,
        **kwargs
    ) -> None:
        super().__init__(message, code="SCRAPER_ERROR", **kwargs)
        self._add_rut_context(rut, hilo_id)
        self.url = url
        self.selector = selector
        
        if url:
            self.details["url"] = url
        if selector:
            self.details["selector"] = selector


# ==================== Utilidades ====================

def handle_exception(exc: Exception, context: dict[str, Any] | None = None) -> AppException:
    """
    Convierte cualquier excepción a AppException si no lo es ya.
    
    Útil para normalizar excepciones en handlers globales.
    
    Args:
        exc: Excepción original
        context: Contexto adicional a agregar
        
    Returns:
        AppException con la información del error
        
    Example:
        >>> try:
        ...     risky_operation()
        ... except Exception as e:
        ...     app_exc = handle_exception(e, {"operation": "risky_operation"})
        ...     return app_exc.to_dict()
    """
    if isinstance(exc, AppException):
        if context:
            exc.details.update(context)
        return exc
    
    return AppException(
        message=str(exc),
        code="UNHANDLED_ERROR",
        details={
            "original_type": type(exc).__name__,
            **(context or {})
        }
    )