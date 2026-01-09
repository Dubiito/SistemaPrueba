"""
Programa principal para procesamiento de RUTs.

Punto de entrada unificado para ejecutar los procesadores de AFP, CCAF
y Empresa en Un Día. Soporta ejecución individual o combinada.
"""

import asyncio
import json
import os

import pyodbc

import json
from core.logging_config import setup_logging, get_logger
from core.config import settings, parse_args
from core.exceptions import DatabaseException, ProcessorException
from core import DatabaseManager
from processors import (
    AFPProcessor, 
    CCAFProcessor, 
    EmpresaUnDiaProcessor, 
    ProcessConfig,
    NICProcessor
)

# Configurar logging
setup_logging(settings.logging.level)
logger = get_logger(__name__)

# ==================== OBTENCIÓN DE RUTS ====================

async def obtener_ruts_sqlserver(
    tipo_lista: str = "personas_entre_30_50",
    max_rows: int = 500
) -> list[str]:
    """
    Obtiene lista de RUTs desde SQL Server de forma asíncrona.
    
    Args:
        tipo_lista: Tipo de lista a obtener
        max_rows: Máximo de filas a retornar
        
    Returns:
        Lista de RUTs
    """
    connection_string = (
        f"Driver={{SQL Server}};"
        f"SERVER={settings.database.procesos_server};"
        f"DATABASE={settings.database.procesos_database};"
        f"UID={settings.database.procesos_user};"
        f"PWD={settings.database.procesos_password}"
    )
    
    query = f"""
    declare @li_err int, @ls_msg varchar(1000), @ls_json varchar(max), @lx_out xml
    exec @li_err = dbo.pe_know_proceso_verifrut_getlstrut
        @as_tiplist='{tipo_lista}' 
        ,@ai_maxrows={max_rows}
        ,@ai_faseproc=0
        ,@as_jsonout=@ls_json output
    select json = @ls_json
    """
    
    def _sync_query():
        """Ejecuta la query de forma síncrona."""
        try:
            db = DatabaseManager()
            row_result = db.execute_query("procesos", query)
            conn = pyodbc.connect(connection_string, autocommit=True)
            cursor = conn.cursor()
            cursor.execute(query)
            row = cursor.fetchone()
            cursor.close()
            conn.close()
            
            if row and row[0]:
                data: list[dict] = json.loads(row[0])
                return [f"{item.get("rut")}-{item.get("dv")}" for item in data if item["rut"] and item["dv"]]
            return []
        except DatabaseException("Error en query SQL Server", "procesos", query) as e:
            raise e
    
    try:
        loop = asyncio.get_event_loop()
        ruts = await loop.run_in_executor(None, _sync_query)
        if ruts:
            logger.info(f"✅ {len(ruts)} RUTs obtenidos desde SQL Server")
        else:
            logger.warning("No se obtuvieron RUTs desde SQL Server")
        return ruts
    except DatabaseException as e:
        raise DatabaseException("Error al conectar a SQL Server", "procesos", query) from e


# ==================== CLASE PRINCIPAL ====================

class MainProcess:
    """Clase principal para orquestar procesadores."""
    
    def __init__(self, config: ProcessConfig | None = None):
        self.config = config or ProcessConfig()
        self.afp_processor: AFPProcessor | None = None
        self.ccaf_processor: CCAFProcessor | None = None
        self.empresa_processor: EmpresaUnDiaProcessor | None = None
    
    async def obtener_ruts(
        self, 
        tipo_lista: str = "personas_entre_30_50",
        max_rows: int = 500
    ) -> list[str]:
        """Obtiene RUTs desde SQL Server."""
        return await obtener_ruts_sqlserver(tipo_lista, max_rows)
    
    async def ejecutar_afp(self, ruts: list[str] | None = None) -> None:
        """
        Ejecuta el procesador de AFP.
        
        Args:
            ruts: Lista opcional de RUTs. Si no se provee, obtiene de BD.
        """
        logger.info("=" * 60)
        logger.info("INICIANDO PROCESADOR AFP")
        logger.info("=" * 60)
        
        self.afp_processor = AFPProcessor(config=self.config)
        
        try:
            if ruts:
                settings.json.load_ruts(ruts)
            await self.afp_processor.ejecutar()
        except ProcessorException("Error en ejecución de procesos") as e:
            raise e
        finally:
            await self.afp_processor.close()
    
    async def ejecutar_ccaf(self, ruts: list[str] | None = None) -> None:
        """
        Ejecuta el procesador de CCAF.
        
        Args:
            ruts: Lista opcional de RUTs. Si no se provee, obtiene de BD.
        """
        logger.info("=" * 60)
        logger.info("INICIANDO PROCESADOR CCAF")
        logger.info("=" * 60)
        
        self.ccaf_processor = CCAFProcessor(config=self.config)
        
        try:
            if ruts:
                settings.json.load_ruts(ruts)
            await self.ccaf_processor.ejecutar()
        except ProcessorException("Error en ejecución de procesos") as e:
            raise e
        finally:
            await self.ccaf_processor.close()
    
    async def ejecutar_empresa_dia(self, ruts: list[str] | None = None) -> None:
        """
        Ejecuta el procesador de Empresa en Un Día.
        
        Args:
            ruts: Lista opcional de RUTs. Si no se provee, obtiene de BD.
        """
        logger.info("=" * 60)
        logger.info("INICIANDO PROCESADOR EMPRESA EN UN DÍA")
        logger.info("=" * 60)
        
        self.empresa_processor = EmpresaUnDiaProcessor(config=self.config)
        
        try:
            if ruts:
                settings.json.load_ruts(ruts)
            await self.empresa_processor.ejecutar()
        except ProcessorException("Error en ejecución de procesos") as e:
            raise e
        finally:
            await self.empresa_processor.close()

    async def ejecutar_nic(self, dominios: list[str] | None = None):
        """
        Ejecuta el procesador de NIC.
        
        Args:
            dominios: Lista opcional de dominios. Si no se provee, obtiene de BD.
        """
        logger.info("=" * 60)
        logger.info("INICIANDO PROCESADOR EMPRESA EN UN DÍA")
        logger.info("=" * 60)
        
        self.nic_processor = NICProcessor(config=self.config)
        
        try:
            #if dominios:
                #await self.nic_processor.cargar_dominios(dominios)
            await self.nic_processor.ejecutar(dominios)
        except ProcessorException("Error en ejecución de procesos") as e:
            raise e
        finally:
            await self.nic_processor.close()


# ==================== BUCLE PRINCIPAL ====================

async def main(
    modo: str,
    cargar_dominios: bool = False,
    cargar_ruts: bool = False,
    tipo_lista: str = "personas_entre_30_50",
    max_rows: int = 500
) -> None:
    """
    Bucle principal del programa.
    
    Args:
        modo: Modo de ejecución (afp, ccaf, empresa, todos)
        cargar_ruts: Si cargar RUTs desde SQL Server
        tipo_lista: Tipo de lista para obtener RUTs
        max_rows: Máximo de RUTs a obtener
    """
    logger.info("🔍 Iniciando sistema de procesamiento de RUTs...")
    logger.info(f"   Modo: {modo}")
    logger.info(f"   Cargar RUTs: {cargar_ruts}")
    
    config = ProcessConfig()
    process = MainProcess(config)
    
    # Obtener RUTs si es necesario
    ruts = None
    if cargar_ruts:
        ruts = await process.obtener_ruts(tipo_lista, max_rows)
        if not ruts:
            logger.warning("No se obtuvieron RUTs. Continuando con pendientes en BD...")
    
    # Obtener RUTs si es necesario
    dominios = None
    if cargar_dominios:
        dominios = ["hola", "noticiero", "cnn", "youtube", "google"]
        if not dominios:
            logger.warning("No se obtuvieron RUTs. Continuando con pendientes en BD...")
    
    try:
        match modo:
            case "afp":
                await process.ejecutar_afp(ruts)
            case "ccaf":
                await process.ejecutar_ccaf(ruts)
            case "empresa":
                await process.ejecutar_empresa_dia(ruts)
            case "nic":
                await process.ejecutar_nic(dominios)
            case "todos":
                await process.ejecutar_todos(ruts)
            case _:
                logger.error(f"Modo no reconocido: {modo}")
                return
        
        logger.info("✅ Procesamiento finalizado")
        
    except KeyboardInterrupt as e:
        logger.info("⚠️ Procesamiento interrumpido por el usuario")
    except ProcessorException as e:
        raise ProcessorException(f"💥 Error al iniciar procesamiento de ruts") from e


if __name__ == "__main__":
    args = parse_args()

    # Configurar variables de entorno desde args
    if args.sin_proxy:
        os.environ["USAR_PROXY"] = "false"
    
    # Modo único
    if args.modo == "nic":
        asyncio.run(main(
            modo=args.modo,
            cargar_dominios=not args.sin_cargar
        ))
    else:
        asyncio.run(main(
            modo=args.modo,
            cargar_ruts=not args.sin_cargar,
            tipo_lista=args.tipo_lista,
            max_rows=args.max_rows
        ))
