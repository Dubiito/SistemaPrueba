"""
Módulo Core - Configuración y componentes base del sistema.

Este módulo contiene:
- Configuraciones centralizadas
- Manejo de bases de datos
- Excepciones personalizadas
- Utilidades de logging
- Parseo de argumento CLI
- Configuración json
"""
from .config import (
    Settings,
    DatabaseSettings,
    settings,
)
from .database import DatabaseManager, AsyncDatabaseManager
from .exceptions import (
    AppException,
    DatabaseException,
    ServiceException,
    ValidationException,
)
from .logging_config import setup_logging, get_logger

__all__ = [
    # Configuración
    "Settings",
    "DatabaseSettings", 
    "OllamaSettings",
    "OCRSettings",
    "settings",
    # Base de datos
    "DatabaseManager",
    "AsyncDatabaseManager",
    # Excepciones
    "AppException",
    "DatabaseException",
    "ServiceException",
    "ValidationException",
    # Logging
    "setup_logging",
    "get_logger",
]
