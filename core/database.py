"""
Gestión unificada de conexiones a bases de datos.

Proporciona managers para SQL Server (sync) y PostgreSQL (async).
"""
import socket
from contextlib import asynccontextmanager, contextmanager
from typing import Any, Generator, Optional

import pyodbc

from .config import settings
from .exceptions import DatabaseException
from .logging_config import get_logger

logger = get_logger(__name__)


class DatabaseManager:
    """
    Gestor de conexiones a bases de datos SQL Server.
    
    Implementa el patrón singleton y proporciona métodos para ejecutar
    queries de forma segura con manejo automático de conexiones.
    """
    
    _instance: Optional["DatabaseManager"] = None
    
    def __new__(cls) -> "DatabaseManager":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self) -> None:
        if self._initialized:
            return
        self._connections: dict[str, pyodbc.Connection] = {}
        self._initialized = True
        logger.info("DatabaseManager inicializado")
    
    @contextmanager
    def get_connection(
        self, 
        connection_type: str = "procesos"
    ) -> Generator[pyodbc.Connection, None, None]:
        """
        Context manager para obtener una conexión a la base de datos.
        
        Args:
            connection_type: Tipo de conexión (procesos).
            
        Yields:
            Conexión a la base de datos.
        """
        connection_string = settings.database.get_connection_string(connection_type)
        
        if not connection_string:
            raise DatabaseException(
                f"Tipo de conexión no válido: {connection_type}",
                db_type=connection_type
            )
        
        conn = None
        try:
            conn = pyodbc.connect(connection_string, timeout=settings.db_timeout, autocommit=True)
            yield conn
        except pyodbc.Error as e:
            logger.error(f"Error de conexión a {connection_type}: {e}")
            raise DatabaseException(
                f"Error de conexión: {str(e)}",
                db_type=connection_type
            )
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
    
    def execute_query(
        self,
        connection_type: str,
        query: str,
        *params: Any,
    ) -> list[dict[str, Any]]:
        """
        Ejecuta una query y retorna los resultados como lista de diccionarios.
        
        Args:
            connection_type: Tipo de conexión.
            query: Query SQL a ejecutar.
            params: Parámetros para la query.
            
        Returns:
            Lista de diccionarios con los resultados.
        """
        with self.get_connection(connection_type) as conn:
            cursor = conn.cursor()
            try:
                if params:
                    cursor.execute(query, params)
                else:
                    cursor.execute(query)
                
                if cursor.description:
                    columns = [col[0] for col in cursor.description]
                    return [dict(zip(columns, row)) for row in cursor.fetchall()]
                return []
            except pyodbc.Error as e:
                logger.error(f"Error ejecutando query: {e}")
                raise DatabaseException(
                    f"Error en query: {str(e)}",
                    db_type=connection_type,
                    query=query[:200]
                )
            finally:
                cursor.close()
    
    def execute_stored_procedure(
        self,
        proc_name: str,
        params: Optional[dict[str, Any]] = None,
        connection_type: str = "raw"
    ) -> list[dict[str, Any]]:
        """
        Ejecuta un stored procedure.
        
        Args:
            proc_name: Nombre del procedimiento almacenado.
            params: Diccionario de parámetros.
            connection_type: Tipo de conexión.
            
        Returns:
            Lista de diccionarios con los resultados.
        """
        param_str = ""
        if params:
            param_str = ", ".join(
                f"{k}={v!r}" if isinstance(v, str) else f"{k}={v}"
                for k, v in params.items()
            )
        
        query = f"EXEC {proc_name} {param_str}"
        return self.execute_query(query, connection_type=connection_type)


class AsyncDatabaseManager:
    """
    Gestor de conexiones asíncronas a PostgreSQL.
    
    Utiliza asyncpg con pool de conexiones para mejor rendimiento.
    """
    
    def __init__(self, config: Optional[dict] = None) -> None:
        """
        Inicializa el manager.
        
        Args:
            config: Dict con host, port, database, user, password.
                   Si no se provee, usa settings.database.
        """
        self.pool = None
        self.id_pc = socket.gethostname()
        self._config = config
        self._initialized = False
    
    async def initialize(self, min_size: int = 2, max_size: int = 10) -> None:
        """Inicializa el pool de conexiones."""
        if self._initialized and self.pool is not None:
            return
        
        try:
            import asyncpg
            
            if self._config:
                config = self._config
            else:
                config = settings.database.get_postgres_config()
            
            self.pool = await asyncpg.create_pool(
                host=config["host"],
                port=config["port"],
                database=config["database"],
                user=config["user"],
                password=config["password"],
                min_size=min_size,
                max_size=max_size,
                command_timeout=60
            )
            self._initialized = True
            logger.info("Pool de conexiones PostgreSQL inicializado")
        except ImportError:
            logger.warning("asyncpg no disponible, PostgreSQL async deshabilitado")
        except Exception as e:
            logger.error(f"Error inicializando pool PostgreSQL: {e}")
            raise DatabaseException(f"Error inicializando PostgreSQL: {e}", db_type="postgres")
    
    @asynccontextmanager
    async def acquire(self):
        """Context manager para adquirir una conexión del pool."""
        if self.pool is None:
            await self.initialize()
        async with self.pool.acquire() as connection:
            yield connection
    
    async def execute(self, query: str, *args) -> str:
        """Ejecuta una query sin retorno de datos."""
        async with self.acquire() as conn:
            return await conn.execute(query, *args)
    
    async def fetch(self, query: str, *args) -> list:
        """Ejecuta una query y retorna todos los resultados."""
        async with self.acquire() as conn:
            return await conn.fetch(query, *args)
    
    async def fetchrow(self, query: str, *args):
        """Ejecuta una query y retorna la primera fila."""
        async with self.acquire() as conn:
            return await conn.fetchrow(query, *args)
    
    async def fetchval(self, query: str, *args) -> Any:
        """Ejecuta una query y retorna el primer valor."""
        async with self.acquire() as conn:
            return await conn.fetchval(query, *args)
    
    async def close(self) -> None:
        """Cierra el pool de conexiones."""
        if self.pool:
            await self.pool.close()
            self.pool = None
            logger.info("Pool de conexiones PostgreSQL cerrado")


# Funciones de conveniencia para acceso global
_db_manager: Optional[DatabaseManager] = None
_async_db_manager: Optional[AsyncDatabaseManager] = None


def get_db_manager() -> DatabaseManager:
    """Obtiene instancia singleton del DatabaseManager."""
    global _db_manager
    if _db_manager is None:
        _db_manager = DatabaseManager()
    return _db_manager


def get_async_db_manager() -> AsyncDatabaseManager:
    """Obtiene instancia singleton del AsyncDatabaseManager."""
    global _async_db_manager
    if _async_db_manager is None:
        _async_db_manager = AsyncDatabaseManager()
    return _async_db_manager
