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

from core.logging_config import get_logger, AsyncPrintLock
from core.exceptions import ProcessorException, DatabaseException
from core.database import AsyncDatabaseManager
from scrapers.ccaf import CCAFScraper
from .config import ProcessConfig

logger = get_logger(__name__)


class CCAFProcessor:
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
    
    async def verificar_tablas(self) -> None:
        """Crea las tablas necesarias si no existen."""
        db = await self._ensure_db()
        
        queries = [
            """
            CREATE TABLE IF NOT EXISTS ccaf_ruts_pendientes (
                id SERIAL PRIMARY KEY,
                rut TEXT UNIQUE NOT NULL,
                procesado INTEGER DEFAULT 0,
                id_pc TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ccaf_resultados_cajas (
                id SERIAL PRIMARY KEY,
                rut TEXT NOT NULL,
                resultado TEXT NOT NULL,
                ind_andes TEXT DEFAULT '0',
                ind_araucana TEXT DEFAULT '0',
                ind_heroes TEXT DEFAULT '0',
                ind_18_sep TEXT DEFAULT '0',
                detalle_json TEXT,
                fecha_procesado TIMESTAMP,
                id_pc TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_ccaf_procesado_pc 
            ON ccaf_ruts_pendientes(procesado, id_pc)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_ccaf_resultados_rut 
            ON ccaf_resultados_cajas(rut)
            """,
        ]
        
        for query in queries:
            try:
                await db.execute(query)
            except Exception as e:
                logger.warning(f"Error creando tabla/índice: {e}")
                raise e
        
        logger.info("✅ Tablas CCAF verificadas/creadas")
    
    async def cargar_ruts(self, ruts: list[str]) -> int:
        """
        Carga RUTs iniciales para procesamiento.
        
        Args:
            ruts: Lista de RUTs a cargar
            
        Returns:
            Número de RUTs cargados
        """
        if not ruts:
            return 0
        
        db = await self._ensure_db()
        import socket
        id_pc = socket.gethostname()
        
        count = 0
        for rut in ruts:
            try:
                await db.execute(
                    """
                    INSERT INTO ccaf_ruts_pendientes (rut, id_pc)
                    VALUES ($1, $2)
                    ON CONFLICT (rut) DO NOTHING
                    """,
                    rut, id_pc
                )
                count += 1
            except DatabaseException as e:
                raise DatabaseException("Error al insertar datos en ccaf_ruts_pendientes", "postgresql", "INSERT INTO ccaf_ruts_pendientes (rut, id_pc) VALUES ($1, $2) ON CONFLICT (rut) DO NOTHING") from e
        
        logger.info(f"✅ {count} RUTs CCAF cargados")
        return count
    
    async def obtener_pendientes(self) -> list[str]:
        """Obtiene lista de RUTs pendientes de procesar."""
        db = await self._ensure_db()
        import socket
        id_pc = socket.gethostname()
        
        rows = await db.fetch(
            """
            SELECT rut 
            FROM ccaf_ruts_pendientes 
            WHERE procesado = 0 AND id_pc = $1
            """,
            id_pc
        )
        return [row['rut'] for row in rows]
    
    async def marcar_procesado(
        self, 
        rut: str, 
        resultado: str, 
        flags: dict[str, str]
    ) -> None:
        """Marca un RUT como procesado con su resultado."""
        db = await self._ensure_db()
        import socket
        id_pc = socket.gethostname()
        
        async with db.acquire() as conn:
            async with conn.transaction():
                # Insertar resultado
                await conn.execute(
                    """
                    INSERT INTO ccaf_resultados_cajas (
                        rut, resultado, detalle_json, 
                        fecha_procesado, id_pc
                    )
                    VALUES ($1, $2, $3, $4, $5)
                    """,
                    rut,
                    resultado,
                    json.dumps(flags, ensure_ascii=False),
                    datetime.now(),
                    id_pc
                )
                
                # Marcar como procesado
                await conn.execute(
                    """
                    UPDATE ccaf_ruts_pendientes
                    SET procesado = 1
                    WHERE rut = $1 AND id_pc = $2
                    """,
                    rut, id_pc
                )
        
        await AsyncPrintLock.print(f"✅ RUT {rut} marcado como procesado (CCAF)")
    
    async def procesar_rut(
        self, 
        rut: str, 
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
        scraper = CCAFScraper()
        
        for intento in range(self.config.max_intentos_por_rut):
            try:
                await AsyncPrintLock.print(
                    f"Intento {intento + 1}/{self.config.max_intentos_por_rut} para {rut}",
                    hilo_id
                )
                
                new_hilo_id = await self.config.assigner_id(self.name_task, self._assignment_lock)
                
                if new_hilo_id:
                    hilo_id = new_hilo_id
                     
                await asyncio.sleep(1)
                
                await self.config.assigner_nodo(rut, hilo_id)
                
                resultado, estado = await scraper.ejecutar(
                    rut,
                    hilo_id,
                    self.config.max_hilos,
                    usar_proxy=self.config.usar_proxy
                )
                
                await self.config.remove_id(self.name_task, self._assignment_lock)
                
                if resultado:
                    await self.marcar_procesado(rut, estado, resultado)
                    await self.config.unload_rut_json(rut)
                    await self.config.unload_nodo(hilo_id)
                    return resultado
                
                await asyncio.sleep(self.config.delay_entre_intentos)
                
            except ProcessorException as e:
                raise ProcessorException("Error al procesar rut", rut, hilo_id) from e
        
        await AsyncPrintLock.print(
            f"⏭️ No se logró procesar {rut} tras {self.config.max_intentos_por_rut} intentos",
            hilo_id
        )
        await self.config.unload_nodo(hilo_id)
        return None
    
    async def procesar_lote(self, ruts: list[str]) -> dict[str, Any]:
        """
        Procesa un lote de RUTs en paralelo.
        
        Args:
            ruts: Lista de RUTs a procesar
            
        Returns:
            Dict con resultados
        """
        if not ruts:
            return {}
        
        await AsyncPrintLock.print(
            f"🚀 Iniciando procesamiento CCAF de {len(ruts)} RUTs "
            f"con {min(self.config.max_hilos, len(ruts))} hilos"
        )
        
        random.shuffle(ruts)
        
        # Semáforo para limitar concurrencia
        semaphore = asyncio.Semaphore(self.config.max_hilos)
        
        async def procesar_con_semaforo(rut: str, hilo_id: int):
            async with semaphore:
                return await self.procesar_rut(rut, hilo_id)
        
        # Crear tareas
        tareas = [
            asyncio.create_task(
                procesar_con_semaforo(rut, i % self.config.max_hilos),
                name=f"CCAF_Worker-{i % self.config.max_hilos}"
            )
            for i, rut in enumerate(ruts)
        ]

        # Ejecutar
        resultados_raw = await asyncio.gather(*tareas, return_exceptions=True)
        
        # Procesar resultados
        resultados = {}
        for i, res in enumerate(resultados_raw):
            rut = ruts[i]
            if isinstance(res, Exception):
                resultados[rut] = {"error": str(res)}
            elif res:
                resultados[rut] = res
        
        return resultados
    
    async def ejecutar(self, pendientes: list[str] | None = None) -> None:
        """
        Ejecuta el procesamiento completo con reintentos.
        
        Args:
            pendientes: Lista opcional de RUTs. Si no se provee, obtiene de BD.
        """
        logger.info("🔍 Iniciando sistema de consulta CCAF...")
        
        await self.verificar_tablas()
        
        if pendientes is None:
            pendientes = self.config.ruts
        
        for ciclo in range(1, self.config.max_reintentos_globales + 1):
            if not pendientes:
                logger.info("✅ Todos los RUTs han sido procesados")
                break
            
            logger.info(f"\n📥 Ciclo {ciclo}: procesando {len(pendientes)} RUT(s) pendiente(s)...")
            await self.procesar_lote(pendientes)
            
            logger.info(f"🕒 Esperando {self.config.delay_entre_ciclos} segundos...")
            await asyncio.sleep(self.config.delay_entre_ciclos)
            
            # Verificar pendientes restantes
            pendientes = self.config.ruts
            
            if not pendientes:
                logger.info("✅ Procesamiento completado exitosamente")
                break
            
            logger.info(f"🔁 {len(pendientes)} RUT(s) aún pendientes...")
        
        restantes = self.config.ruts
        if restantes:
            logger.warning(
                f"⚠️ Finalizado tras {self.config.max_reintentos_globales} ciclos. "
                f"Aún hay {len(restantes)} RUT(s) sin procesar."
            )
    
    async def close(self) -> None:
        """Cierra las conexiones."""
        if self.db:
            await self.db.close()
