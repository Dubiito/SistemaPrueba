"""
Módulo de procesadores para consultas masivas.

Contiene procesadores que orquestan los scrapers con la base de datos
para procesamiento en lotes.
"""
from .afp import AFPProcessor
from .ccaf import CCAFProcessor
from .empresa_dia import EmpresaUnDiaProcessor
from .nic import NICProcessor
from .config import ProcessConfig

__all__ = [
    "AFPProcessor",
    "CCAFProcessor",
    "EmpresaUnDiaProcessor",
    "NICProcessor",
    "ProcessConfig",
]
