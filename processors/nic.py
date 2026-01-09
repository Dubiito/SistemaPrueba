"""
Procesador de consultas CCAF.

Orquesta el scraper de CCAF con la base de datos PostgreSQL
para procesamiento masivo de RUTs.
"""
import asyncio
import json
import random
from datetime import datetime
from typing import Any
import traceback

from core.logging_config import get_logger, AsyncPrintLock
from core.database import AsyncDatabaseManager
from core.exceptions import ProcessorException
from scrapers.nic import NICScraper
from .config import ProcessConfig

logger = get_logger(__name__)


class NICProcessor:
    """Procesador de consultas CCAF."""
    
    def __init__(
        self, 
        db: AsyncDatabaseManager | None = None, 
        config: ProcessConfig | None = None
    ):
        self.config = config or ProcessConfig()
        self.db = db
        self._assignment_lock = asyncio.Lock()
        self.name_task: list = []
    
    async def _ensure_db(self) -> AsyncDatabaseManager:
        """Asegura que la conexión a BD esté inicializada."""
        if self.db is None:
            self.db = AsyncDatabaseManager({
                "host": self.config.db_host,
                "port": self.config.db_port,
                "database": self.config.db_name,
                "user": self.config.db_user,
                "password": self.config.db_password,
            })
            await self.db.initialize()
        return self.db
    
    async def procesar_dominio(
        self, 
        dominio: str, 
        hilo_id: int
    ) -> dict[str, str] | None:
        """
        Procesa un RUT hasta éxito o máximo de intentos.
        
        Args:
            rut: RUT a procesar
            hilo_id: ID del hilo
            
        Returns:
            Flags de afiliación o None
        """
        scraper = NICScraper()
        
        for intento in range(self.config.max_intentos_por_rut):
            try:
                await AsyncPrintLock.print(
                    f"Intento {intento + 1}/{self.config.max_intentos_por_rut} para {dominio}",
                    hilo_id
                )
                
                new_hilo_id = await self.config.assigner_id(self.name_task, self._assignment_lock)
                
                if new_hilo_id:
                    hilo_id = new_hilo_id
                            
                await asyncio.sleep(1)
                
                resultado, estado = await scraper.ejecutar(
                    dominio,
                    hilo_id,
                    self.config.max_hilos,
                    usar_proxy=self.config.usar_proxy
                )
                
                await self.config.remove_id(self.name_task, self._assignment_lock)
                
                await asyncio.sleep(self.config.delay_entre_intentos)
                
            except ProcessorException as e:
                raise ProcessorException("Error al procesar dominios en NIC", hilo_id=hilo_id) from e
        
        await AsyncPrintLock.print(
            f"⏭️ No se logró procesar {dominio} tras {self.config.max_intentos_por_rut} intentos",
            hilo_id
        )
        return None
    
    async def procesar_lote(self, dominios: list[str]) -> dict[str, Any]:
        """
        Procesa un lote de dominios en paralelo.
        
        Args:
            dominios: Lista de dominios a procesar
            
        Returns:
            Dict con resultados
        """
        if not dominios:
            return {}
        
        await AsyncPrintLock.print(
            f"🚀 Iniciando procesamiento CCAF de {len(dominios)} RUTs "
            f"con {min(self.config.max_hilos, len(dominios))} hilos"
        )
        
        random.shuffle(dominios)
        
        # Semáforo para limitar concurrencia
        semaphore = asyncio.Semaphore(self.config.max_hilos)
        
        async def procesar_con_semaforo(dominio: str, hilo_id: int):
            async with semaphore:
                return await self.procesar_dominio(dominio, hilo_id)
        
        # Crear tareas
        tareas = [
            asyncio.create_task(
                procesar_con_semaforo(dom, i % self.config.max_hilos),
                name=f"NIC_Worker-{i % self.config.max_hilos}"
            )
            for i, dom in enumerate(dominios)
        ]

        # Ejecutar
        resultados_raw = await asyncio.gather(*tareas, return_exceptions=True)
        
        # Procesar resultados
        resultados = {}
        for i, res in enumerate(resultados_raw):
            dom = dominios[i]
            if isinstance(res, Exception):
                logger.error(f"❌ Error procesando {dom}: {res}")
                logger.error(f"Traceback: {traceback.format_exc()}")
                resultados[dom] = {"error": str(res)}
            elif res:
                resultados[dom] = res
        
        return resultados
    
    async def ejecutar(self, pendientes: list[str] | None = None) -> None:
        """
        Ejecuta el procesamiento completo con reintentos.
        
        Args:
            pendientes: Lista opcional de dominios. Si no se provee, obtiene de BD.
        """
        logger.info("🔍 Iniciando sistema de consulta NIC...")
        
        # await self.verificar_tablas()
        
        if pendientes is None:
            pendientes = ["hola", "cnn", "noticiero", "youtube", "google"]
        
        for ciclo in range(1, self.config.max_reintentos_globales + 1):
            if not pendientes:
                logger.info("✅ Todos los dominios han sido procesados")
                break
            
            logger.info(f"\n📥 Ciclo {ciclo}: procesando {len(pendientes)} dominios pendiente(s)...")
            await self.procesar_lote(pendientes)
            
            logger.info(f"🕒 Esperando {self.config.delay_entre_ciclos} segundos...")
            await asyncio.sleep(self.config.delay_entre_ciclos)
            
            # Verificar pendientes restantes
            pendientes = []
            
            if not pendientes:
                logger.info("✅ Procesamiento completado exitosamente")
                break
            
            logger.info(f"🔁 {len(pendientes)} dominios aún pendientes...")
        
        restantes = []
        if restantes:
            logger.warning(
                f"⚠️ Finalizado tras {self.config.max_reintentos_globales} ciclos. "
                f"Aún hay {len(restantes)} dominio(s) sin procesar."
            )
    
    async def close(self) -> None:
        """Cierra las conexiones."""
        if self.db:
            await self.db.close()
