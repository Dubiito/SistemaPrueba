"""
Configuración para procesadores.

Define la configuración común para todos los procesadores de RUTs.
"""
from dataclasses import dataclass, field
from core import settings
from asyncio import Lock, current_task
from core.exceptions import ProcessorException, DatabaseException
import os

@dataclass
class ProcessConfig:
    """Configuración del proceso de scraping."""
    
    # Intentos
    max_intentos_por_rut: int = int(os.getenv("MAX_INTENTOS_POR_RUT", "10"))
    max_reintentos_globales: int = int(os.getenv("MAX_REINTENTOS_GLOBALES", "5"))
    
    # Concurrencia
    max_hilos: int = settings.json.num_hilos
    
    # Delays
    delay_entre_ciclos: int = int(os.getenv("DELAY_ENTRE_CICLOS", "30"))
    delay_entre_intentos: int = int(os.getenv("DELAY_ENTRE_INTENTOS", "3"))
    
    # Proxy
    usar_proxy: bool = os.getenv("USAR_PROXY", "true").lower() == "true"
    
    # Base de datos
    db_host: str = os.getenv("POSTGRES_HOST", "192.168.1.133")
    db_port: int = int(os.getenv("POSTGRES_PORT", "5432"))
    db_name: str = os.getenv("POSTGRES_DB", "rpa")
    db_user: str = os.getenv("POSTGRES_USER", "postgres")
    db_password: str = os.getenv("POSTGRES_PASSWORD", "Eje123")
    
    @property
    def ruts(self) -> list[str]:
        """Lista de ruts."""
        return settings.json.ruts
    
    async def assigner_nodo(self, rut: str, hilo_id: int) -> None:
        """
        Asignar un nodo en archivo json
        
        :param rut: Rut a procesar
        :type rut: str
        :param hilo_id: ID de hilo en ejecución
        :type hilo_id: int
        """
        settings.json.load_node_rut(rut, hilo_id)
    
    async def unload_nodo(self, hilo_id: int) -> None:
        """
        Eliminar un nodo procesado
        
        :param hilo_id: ID de hilo en ejecución
        :type hilo_id: int
        """
        settings.json.unload_node_rut(hilo_id)
    
    async def unload_rut_json(self, rut: str) -> None:
        """
        Eliminar un rut procesado
        
        :param rut: Rut a procesar
        :type rut: str
        """
        settings.json.unload_ruts(rut)
    
    async def assigner_id(self, task: list, lock: Lock) -> int | None:
        """
        Asignar un ID al hilo en ejecución
        
        :param task: Lista de tareas en ejecución
        :type task: list
        :param lock: Exclusividad simple con Lock
        :type lock: Lock
        :return: Retorna un ID disponible y si no existe retorna None
        """
        task_asyncio = current_task()
        await lock.acquire()
        try:
            task_name = task_asyncio.get_name()
            if not task_name in task:
                    task.append(task_name)
                    task_asyncio.set_name(task_name)
                    return None
            
            sub_text = task_name.split("-")[0]
            
            for new_id in range(self.max_hilos):
                name = f"{sub_text}-{new_id}"
                if name not in task:
                    task.append(name)
                    task_asyncio.set_name(name)
                    return new_id
        except ProcessorException as e:
            raise ProcessorException("Error al asignar ID") from e
        finally:
            await lock.release()
    
    async def remove_id(self, task: list, lock: Lock):
        """
        Elimina un ID ya finalizado
        
        :param task: Lista de tareas en ejecución
        :type task: list
        :param lock: Exclusividad simple con Lock
        :type task: Lock
        """
        task_asyncio = current_task()
        task_name = task_asyncio.get_name()
        async with lock:
            if task_name in task:
                task.remove(task_name)
