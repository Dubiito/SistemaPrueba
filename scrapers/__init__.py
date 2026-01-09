"""
Módulo de scrapers para consultas web.

Contiene scrapers especializados para AFP, CCAF y EmpresaUnDía.
"""
from .afp import AFPScraper
from .ccaf import CCAFScraper
from .empresa_dia import EmpresaUnDiaScraper
from .nic import NICScraper
from core.exceptions import ScraperException

__all__ = [
    "AFPScraper",
    "CCAFScraper",
    "EmpresaUnDiaScraper",
    "NICScraper",
    "ScraperException",
]
