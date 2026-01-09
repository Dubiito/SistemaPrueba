"""
Procesador de consultas AFP.

Orquesta el scraper de AFP con la base de datos PostgreSQL
para procesamiento masivo de RUTs.
"""
import asyncio
import json
import random
from datetime import datetime
from typing import Any

from core.logging_config import get_logger, AsyncPrintLock
from core.database import AsyncDatabaseManager
from scrapers.afp import AFPScraper
from .config import ProcessConfig, ProcessorException

logger = get_logger(__name__)


class AFPProcessor:
    """Procesador de consultas AFP."""
    
    def __init__(
        self, 
        db: AsyncDatabaseManager | None = None, 
        config: ProcessConfig | None = None
    ):
        self.config = config or ProcessConfig()
        self.db = db
        self.scraper = AFPScraper()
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
            CREATE TABLE IF NOT EXISTS afp_ruts_pendientes (
                id SERIAL PRIMARY KEY,
                rut TEXT UNIQUE NOT NULL,
                procesado INTEGER DEFAULT 0,
                id_pc TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS resultados_afp (
                id SERIAL PRIMARY KEY,
                rut TEXT NOT NULL,
                nombre TEXT,
                afp_afiliado INTEGER NOT NULL DEFAULT 0,
                afp_nombre TEXT,
                afp_fecha_afiliacion TEXT,
                afc_afiliado INTEGER NOT NULL DEFAULT 0,
                afc_nombre TEXT,
                afc_fecha_afiliacion TEXT,
                fecha_actualizacion_afp TEXT,
                fecha_actualizacion_afc TEXT,
                detalle_json TEXT NOT NULL,
                fecha_procesado TIMESTAMP NOT NULL,
                id_pc TEXT NOT NULL,
                UNIQUE(rut, fecha_procesado)
            )
            """,
            # Índices
            """
            CREATE INDEX IF NOT EXISTS idx_afp_procesado_pc 
            ON afp_ruts_pendientes(procesado, id_pc)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_resultados_afp_rut 
            ON resultados_afp(rut)
            """,
        ]
        
        for query in queries:
            try:
                await db.execute(query)
            except Exception as e:
                logger.warning(f"Error creando tabla/índice: {e}")
                raise e
        
        logger.info("✅ Tablas AFP verificadas/creadas")
    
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
                    INSERT INTO afp_ruts_pendientes (rut, id_pc)
                    VALUES ($1, $2)
                    ON CONFLICT (rut) DO NOTHING
                    """,
                    rut, id_pc
                )
                count += 1
            except Exception as e:
                raise e
        
        logger.info(f"✅ {count} RUTs AFP cargados")
        return count
    
    async def obtener_pendientes(self) -> list[str]:
        """Obtiene lista de RUTs pendientes de procesar."""
        db = await self._ensure_db()
        import socket
        id_pc = socket.gethostname()
        
        rows = await db.fetch(
            """
            SELECT rut 
            FROM afp_ruts_pendientes 
            WHERE procesado = 0 AND id_pc = $1
            """,
            id_pc
        )
        return [row['rut'] for row in rows]
    
    async def marcar_procesado(
        self, 
        rut: str, 
        resultado: str, 
        detalle: dict[str, Any]
    ) -> None:
        """Marca un RUT como procesado con su resultado."""
        db = await self._ensure_db()
        import socket
        id_pc = socket.gethostname()
        
        # Extraer datos
        nombre = detalle.get('nombre')
        afp_info = detalle.get('afp', {})
        afc_info = detalle.get('afc', {})
        fechas = detalle.get('fechas_actualizacion', {})
        
        async with db.acquire() as conn:
            async with conn.transaction():
                # Insertar resultado
                await conn.execute(
                    """
                    INSERT INTO resultados_afp (
                        rut, nombre, afp_afiliado, afp_nombre, afp_fecha_afiliacion,
                        afc_afiliado, afc_nombre, afc_fecha_afiliacion,
                        fecha_actualizacion_afp, fecha_actualizacion_afc,
                        detalle_json, fecha_procesado, id_pc
                    )
                    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
                    """,
                    rut,
                    nombre,
                    1 if afp_info.get('afiliado') else 0,
                    afp_info.get('nombre'),
                    afp_info.get('fecha_afiliacion'),
                    1 if afc_info.get('afiliado') else 0,
                    afc_info.get('nombre'),
                    afc_info.get('fecha_afiliacion'),
                    fechas.get('afp'),
                    fechas.get('afc'),
                    json.dumps(detalle, ensure_ascii=False),
                    datetime.now(),
                    id_pc
                )
                
                # Marcar como procesado
                await conn.execute(
                    """
                    UPDATE afp_ruts_pendientes
                    SET procesado = 1
                    WHERE rut = $1 AND id_pc = $2
                    """,
                    rut, id_pc
                )
        
        await AsyncPrintLock.print(f"✅ RUT {rut} marcado como procesado (AFP)")
    
    async def procesar_rut(
        self, 
        rut: str, 
        hilo_id: int
    ) -> dict[str, Any] | None:
        """
        Procesa un RUT hasta éxito o máximo de intentos.
        
        Args:
            rut: RUT a procesar
            hilo_id: ID del hilo
            
        Returns:
            Resultado del procesamiento o None
        """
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
                
                # Asignar un nodo
                await self.config.assigner_nodo(rut, hilo_id)
            
                resultado, estado = await self.scraper.ejecutar(
                    rut,
                    hilo_id,
                    self.config.max_hilos,
                    usar_proxy=self.config.usar_proxy
                )
                
                await self.config.remove_id(self.name_task, self._assignment_lock)
                
                if resultado:
                    await self.marcar_procesado(rut, estado or "procesado", resultado)
                    # Eliminar un nodo procesado
                    await self.config.unload_nodo(hilo_id)
                    # Eliminar un rut procesado
                    await self.config.unload_rut_json(rut)
                    return resultado
                
                await asyncio.sleep(self.config.delay_entre_intentos)
                
            except ProcessorException as e:
                raise ProcessorException("Error en procesar rut", rut, hilo_id) from e
        
        await AsyncPrintLock.print(
            f"❌ No se pudo procesar RUT {rut} tras {self.config.max_intentos_por_rut} intentos",
            hilo_id
        )
        # Eliminar un nodo procesado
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
            f"🚀 Iniciando procesamiento AFP de {len(ruts)} RUTs "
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
                name=f"AFP_Worker-{i % self.config.max_hilos}"
            )
            for i, rut in enumerate(ruts)
        ]

        # Ejecutar
        resultados_raw = await asyncio.gather(*tareas, return_exceptions=True)
        
        # Procesar resultados
        resultados = {}
        for i, res in enumerate(resultados_raw):
            rut = ruts[i]
            if isinstance(res, ProcessorException("Error en resultados", rut)):
                resultados[rut] = {"error": str(res)}
            elif res:
                resultados[rut] = res
            else:
                resultados[rut] = {"estado": "no_procesado"}
        
        return resultados
    
    async def ejecutar(self, pendientes: list[str] | None = None) -> None:
        """
        Ejecuta el procesamiento completo con reintentos.
        
        Args:
            pendientes: Lista opcional de RUTs. Si no se provee, obtiene de BD.
        """
        logger.info("🔍 Iniciando sistema de consulta AFP...")
        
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
