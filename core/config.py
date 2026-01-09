"""
Configuración centralizada del sistema.

Utiliza dataclasses y variables de entorno para una configuración
flexible y tipada.
"""
import os
import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from .exceptions import AppException

from dotenv import load_dotenv

# Cargar variables de entorno
load_dotenv()

# ==================== CLI ====================

def parse_args():
    """Parsea argumentos de línea de comandos."""
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Sistema de procesamiento de RUTs y de Causas Civiles o Penales",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  python main.py --modo afp
  python main.py --modo ccaf --max-rows 100
  python main.py --modo todos --bucle
  python main.py --modo empresa --sin-proxy
        """
    )
    
    parser.add_argument(
        "--modo", "-m",
        choices=["afp", "ccaf", "empresa", "nic", "todos"],
        default="ccaf",
        help="Modo de ejecución (default: ccaf)", 
        required=True
    )
    
    parser.add_argument(
        "--max-rows", "-n",
        type=int,
        default=500,
        help="Máximo de RUTs a obtener (default: 500)"
    )
    
    parser.add_argument(
        "--tipo-lista", "-t",
        default="personas_entre_30_50",
        help="Tipo de lista de RUTs (default: personas_entre_30_50)"
    )
    
    parser.add_argument(
        "--sin-cargar",
        action="store_true",
        help="No cargar RUTs nuevos, usar solo pendientes en BD"
    )
    
    parser.add_argument(
        "--delay-ciclo",
        type=int,
        default=300,
        help="Segundos entre ciclos en modo bucle (default: 300)"
    )
    
    parser.add_argument(
        "--sin-proxy",
        action="store_true",
        help="Ejecutar sin usar proxies"
    )
    
    parser.add_argument(
        "--hilos", "-j",
        type=int,
        default=4,
        help="Número máximo de hilos (default: 4)"
    )
    
    return parser.parse_args()

# Instancia global para acceso rápido
args = parse_args()

# =============================================

@dataclass(frozen=True)
class DatabaseSettings:
    """Configuración de conexiones a bases de datos."""
    
    # SQL Server - Procesos
    raw_driver: str = os.getenv("DB_RAW_DRIVER", "SQL Server")
    procesos_server: str = os.getenv("DB_PROCESOS_SERVER", "SRV-PROD-EXTRAC\\SAW_EXTRAC")
    procesos_database: str = os.getenv("DB_PROCESOS_DATABASE", "AW_KNOW_PROCESOS")
    procesos_user: str = os.getenv("DB_PROCESOS_USER", "channel-estandar")
    procesos_password: str = os.getenv("DB_PROCESOS_PASSWORD", "channel-estandar")
    
    # PostgreSQL
    postgres_host: str = os.getenv("POSTGRES_HOST", "192.168.1.133")
    postgres_port: int = int(os.getenv("POSTGRES_PORT", "5432"))
    postgres_database: str = os.getenv("POSTGRES_DB", "rpa")
    postgres_user: str = os.getenv("POSTGRES_USER", "postgres")
    postgres_password: str = os.getenv("POSTGRES_PASSWORD", "Eje123")
    
    def get_connection_string(self, db_type: str) -> str:
        """Genera string de conexión para el tipo de BD especificado."""
        connection_strings = {
            "procesos": self._get_procesos_connection(),
        }
        return connection_strings.get(db_type, "")
    
    def _get_procesos_connection(self) -> str:
        return (
            f"Driver={{{self.raw_driver}}};"
            f"Server={self.procesos_server};"
            f"Database={self.procesos_database};"
            f"UID={self.procesos_user};PWD={self.procesos_password}"
        )
    
    def get_postgres_config(self) -> dict:
        """Retorna configuración de PostgreSQL como diccionario."""
        return {
            "host": self.postgres_host,
            "port": self.postgres_port,
            "database": self.postgres_database,
            "user": self.postgres_user,
            "password": self.postgres_password,
        }

@dataclass(frozen=True)
class LoggingSettings:
    """Configuración de logging."""
    level: str = os.getenv("LOG_LEVEL", "INFO")
    format: str = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    date_format: str = "%Y-%m-%d %H:%M:%S"

@dataclass
class JsonSettings:
    """Configuración de archivos json."""
    config_browser: dict
    """Configuración del navegador."""
    config_rpa: dict
    """Configuración RPA."""
    guion: dict
    """Guión de acciones."""
    ruts: list[str]
    """Lista de ruts a procesar."""
    PATH_JSON_RUTS = Path(__file__).parent.parent / "payload" / "variables.json"
    """Ruta de archivo json con ruts."""
    
    @property
    def browser_launch(self) -> str:
        """ Tipo de navegador (por defecto Chrome) """
        return self.config_rpa.get("browser", "Chrome").lower()
    
    @property
    def num_hilos(self) -> int:
        """ Número de hilos (por defecto 4) """
        return int(self.config_rpa.get("new_instance", "4"))
    
    @property
    def host(self) -> str:
        """ Host de lanzamiento """
        return self.config_browser.get("host", "")
    
    @property
    def headless(self) -> bool:
        """ Headless de navegador (por defecto False) """
        return bool(self.config_browser.get("headless", "False"))
    
    @property
    def args_browser(self) -> list:
        """ Argumentos del navegador """
        return self.config_browser.get("args", "")

    def load_node_rut(self, rut: str, hilo_id: int) -> None:
        """
        Cargar nodos de procesamiento por rut en archivo json
        
        :param rut: Rut a procesar
        :type rut: str
        :param hilo_id: ID de hilo en ejecución
        :type hilo_id: int
        """
        if not os.path.exists(self.PATH_JSON_RUTS):
            raise OSError
        
        try:
            with open(self.PATH_JSON_RUTS, "r", encoding="utf-8") as file:
                data = json.load(file)
                
            with open(self.PATH_JSON_RUTS, "w", encoding="utf-8") as file:
                data["nodos"].update({
                    f"nodo_{hilo_id}": rut
                })
                json.dump(data, file, indent=4, ensure_ascii=False)
        except Exception as e:
            raise Exception("Error")
    
    def unload_node_rut(self, hilo_id: int) -> None:
        """
        Eliminar nodos procesados por rut en archivo json
        
        :param hilo_id: ID de hilo en ejecución
        :type hilo_id: int
        """
        if not os.path.exists(self.PATH_JSON_RUTS):
            raise OSError
        
        try:
            with open(self.PATH_JSON_RUTS, "r", encoding="utf-8") as file:
                data = json.load(file)
                
            with open(self.PATH_JSON_RUTS, "w", encoding="utf-8") as file:
                del data["nodos"][f"nodo_{hilo_id}"]
                json.dump(data, file, indent=4, ensure_ascii=False)
        except Exception as e:
            raise e
    
    def unload_ruts(self, rut: str) -> None:
        """
        Eliminar ruts procesados en archivo json
        
        :param ruts: Rut procesado
        :type ruts: list[str]
        """
        if not os.path.exists(self.PATH_JSON_RUTS):
            raise OSError

        try:
            with open(self.PATH_JSON_RUTS, "r", encoding="utf-8") as file:
                data = json.load(file)
            
            with open(self.PATH_JSON_RUTS, "w", encoding="utf-8") as file:
                self.ruts.remove(rut)
                data["pg_selector"]["data"]["ruts"] = self.ruts
                json.dump(data, file, indent=4, ensure_ascii=False)
        except Exception as e:
            raise e
    
    def load_ruts(self, ruts: list[str] | None = None) -> list[str]:
        """
        Cargar ruts en archivo json
        
        :param ruts: Lista de ruts
        :type ruts: list[str] | None
        """
        from random import shuffle
        
        try:
            if ruts:
                self.ruts = ruts
            
            shuffle(self.ruts)
            
            dict_json = {
                "nodos": {},
                "pg_selector": {
                    "data": {
                        "ruts": self.ruts
                    }
                }
            }
            
            if not os.path.exists(self.PATH_JSON_RUTS):
                raise OSError
        
            with open(self.PATH_JSON_RUTS, "w", encoding="utf-8") as file:
                json.dump(dict_json, file, indent=4, ensure_ascii=False)
        except AppException as e:
            raise AppException("Error en cargar ruts", code="JSON_ERROR") from e
    
    def get_config_events(self, key_filter: str, value_filter: str, data_search: str):
        """Obtiene un valor filtrado del JSON

        Args:
            config (list[dict]): Configuracion de payload JSON
            key_filter (str): Accion a filtrar
            value_filter (str): Tipo de acción a filtrar
            data_search (str): Información a buscar

        Raises:
            e: Error al buscar la información en el JSON

        Returns:
            Any: Retorna el valor filtrado
        """
        try:
            for data in self.guion:
                result = [data["params"][data_search] for k, v in data.items() if k == key_filter and value_filter in v]
                if result:
                    return result[0] if len(result) >= 1 else ""
        except Exception as e:
            raise e
    
            

@lru_cache(maxsize=None)
def get_json() -> JsonSettings:
    """Obtiene instancia singleton de JsonSettings

    Raises:
        e: No se puede procesar el archivo json

    Returns:
        JsonSettings: Configuración json
    """
    from os import stat
    
    TYPE_JSON: str = args.modo
    BASE_DIR = Path(__file__).parent.parent
    ruts: list[str]
    
    try:
        PATH_JSON = BASE_DIR / "payload" / f"{TYPE_JSON}.json"
        PATH_DATA = BASE_DIR / "payload" / "variables.json"
        
        with open(PATH_JSON, 'r', encoding="utf-8") as settings:
            SETTINGS = json.load(settings)
            
        with open(PATH_DATA, 'r', encoding="utf-8") as data:
            DATA = json.load(data) if stat(PATH_DATA).st_size > 0 else []
            ruts = DATA["pg_selector"]["data"]["ruts"] if DATA else []
        
        return JsonSettings(SETTINGS["config_browser"], SETTINGS["config_rpa"], SETTINGS["guion"], ruts)
    except AppException as e:
        raise AppException("Error en el proceso de extracción del archivo json", code="JSON_ERROR", details={"name_json": TYPE_JSON, "path_json": BASE_DIR}) from e

@dataclass
class Settings:
    """Contenedor principal de todas las configuraciones."""
    database: DatabaseSettings = field(default_factory=DatabaseSettings)
    logging: LoggingSettings = field(default_factory=LoggingSettings)
    json: JsonSettings = field(default_factory=lambda: get_json())
    
    # Constantes
    #http_headers: dict = field(default_factory=lambda: {
    #    "Content-Type": "application/json",
    #    "User-Agent": "ScrapingApp/1.0"
    #})
    
    # Timeouts
    request_timeout: int = 30
    db_timeout: int = 60
    
    # Directorios
    base_dir: Path = field(default_factory=lambda: Path(__file__).parent.parent)
    screenshots_dir: Path = field(default_factory=lambda: Path(__file__).parent.parent / "screenshots")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Obtiene instancia singleton de Settings."""
    return Settings()

# Instancia global para acceso rápido
settings = get_settings()

