"""
Configuración centralizada de logging.

Proporciona funciones para configurar y obtener loggers consistentes.
"""
import asyncio
import logging
import sys
from typing import Optional

from .config import settings


class AsyncPrintLock:
    """Lock asíncrono para impresión thread-safe."""
    _lock: Optional[asyncio.Lock] = None
    
    @classmethod
    def _get_lock(cls) -> asyncio.Lock:
        if cls._lock is None:
            cls._lock = asyncio.Lock()
        return cls._lock
    
    @classmethod
    async def print(cls, message: str, hilo_id: Optional[int] = None) -> None:
        """Imprime mensaje de forma thread-safe."""
        async with cls._get_lock():
            prefix = f"[HILO {hilo_id}] " if hilo_id is not None else ""
            print(f"{prefix}{message}")


def setup_logging(
    level: Optional[str] = None,
    format_str: Optional[str] = None,
    date_format: Optional[str] = None
) -> None:
    """
    Configura el sistema de logging.
    
    Args:
        level: Nivel de logging (DEBUG, INFO, WARNING, ERROR, CRITICAL).
        format_str: Formato del mensaje de log.
        date_format: Formato de fecha.
    """
    log_level = level or settings.logging.level
    log_format = format_str or settings.logging.format
    log_date_format = date_format or settings.logging.date_format

    # Configuración básica
    logging.basicConfig(
        level=getattr(logging, log_level.upper()),
        format=log_format,
        datefmt=log_date_format,
        handlers=[
            logging.StreamHandler(sys.stdout),
        ]
    )
    
    # Reducir verbosidad de librerías externas
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)
    logging.getLogger("aiohttp").setLevel(logging.WARNING)
    logging.getLogger("asyncpg").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """
    Obtiene un logger configurado.
    
    Args:
        name: Nombre del logger (normalmente __name__).
        
    Returns:
        Logger configurado.
    """
    return logging.getLogger(name)


class LoggerMixin:
    """Mixin para agregar logging a clases."""
    
    @property
    def logger(self) -> logging.Logger:
        """Obtiene logger para la clase."""
        if not hasattr(self, "_logger"):
            self._logger = get_logger(self.__class__.__name__)
        return self._logger
