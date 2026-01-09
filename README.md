# Sistema Unificado de Scraping y Procesamiento

Sistema Flask modular para scraping web, procesamiento de documentos legales y automatización de tareas.

## 📁 Estructura del Proyecto

```
proyecto/
├── app.py                      # Punto de entrada principal
├── requirements.txt            # Dependencias Python
├── .env.example                # Variables de entorno (ejemplo)
│
├── core/                       # Módulo central
│   ├── __init__.py             # Exports del módulo
│   ├── config.py               # Configuración centralizada (Settings)
│   ├── database.py             # Gestores de base de datos
│   ├── exceptions.py           # Jerarquía de excepciones
│   └── logging_config.py       # Configuración de logging
│
├── services/                   # Servicios compartidos
│   ├── __init__.py
│   ├── ollama.py               # Servicio Ollama (LLM)
│   ├── soap.py                 # Cliente SOAP unificado
│   ├── proxy.py                # Gestión de proxies
│   ├── queue.py                # Sistema de colas
│   └── text_processing.py      # Procesamiento de texto
│
├── api/                        # Blueprints Flask
│   ├── __init__.py             # Registro automático
│   ├── dealernet.py            # API Dealernet
│   ├── ollama_proxy.py         # Proxy Ollama
│   ├── proxy.py                # API de proxies
│   ├── diario_oficial.py       # API Diario Oficial
│   ├── muertes_presuntas.py    # API muertes presuntas
│   ├── documentos.py           # API documentos EMP1
│   └── judicial.py             # API judicial
│
├── workers/                    # Workers de procesamiento
│   ├── __init__.py
│   ├── base.py                 # Worker base abstracto
│   ├── penal_worker.py         # Worker penal
│   └── civil_worker.py         # Worker civil
│
├── controllers/                # (Legacy - en proceso de migración)
└── utils/                      # (Legacy - migrado a services/)
```

## 🚀 Instalación

### 1. Clonar y crear entorno virtual
```bash
git clone <repository-url>
cd proyecto
python -m venv venv
venv\Scripts\activate  # Windows
```

### 2. Instalar dependencias
```bash
pip install -r requirements.txt
playwright install chromium
```

### 3. Configurar variables de entorno
```bash
copy .env.example .env
# Editar .env con los valores correctos
```

### 4. Ejecutar
```bash
python app.py
```

## 📡 API Endpoints

### Health Check
- `GET /health` - Estado del sistema
- `GET /` - Información y lista de endpoints

### Ollama (`/api/ollama`)
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| POST | `/chat` | Chat con modelo LLM |
| POST | `/generate` | Generación de texto |
| POST | `/embed` | Generación de embeddings |
| GET | `/tags` | Listar modelos disponibles |
| GET | `/ps` | Estado de procesos |

### Dealernet (`/api/dealernet`)
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/precios/planes` | Precios de planes |
| GET | `/vehiculo/{vin}` | Info vehículo por VIN |

### Proxy (`/api/tl`)
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| POST | `/proxy` | Obtener proxy disponible |

### Diario Oficial (`/api`)
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| POST | `/subir_documento` | Subir documento para procesamiento |

### Muertes Presuntas (`/api/muertes`)
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| POST | `/process` | Procesar documentos de muertes |

### Documentos EMP1 (`/api/docs`)
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| POST | `/emp1` | Procesar documento EMP1 |

### Judicial (`/api/judicial`)
| Método | Endpoint | Descripción |
|--------|----------|-------------|
| POST | `/process` | Procesar causa judicial |
| GET | `/queue/status` | Estado de la cola |

## ⚙️ Configuración

### Variables de Entorno

| Variable | Descripción | Default |
|----------|-------------|---------|
| `APP_HOST` | Host del servidor | 0.0.0.0 |
| `APP_PORT` | Puerto del servidor | 5321 |
| `APP_DEBUG` | Modo debug | false |
| `OLLAMA_URL` | URL servidor Ollama | http://localhost:11434 |
| `OLLAMA_MODEL` | Modelo LLM | qwen3:30b |
| `DB_RAW_SERVER` | Servidor BD RAW | - |
| `DB_ML_SERVER` | Servidor BD ML | - |
| `DB_USER` | Usuario BD | - |
| `DB_PASSWORD` | Contraseña BD | - |
| `LOG_LEVEL` | Nivel de logging | INFO |

### Uso Programático

```python
from core import Settings, DatabaseManager, get_logger
from services import OllamaService, SOAPService, TextProcessor

# Configuración
settings = Settings()
logger = get_logger(__name__)

# Servicios
ollama = OllamaService(settings.ollama)
soap = SOAPService()
text = TextProcessor(settings.ollama)

# Base de datos
db = DatabaseManager(settings.database)
results = db.execute_query("SELECT * FROM tabla")

# Ollama
response = ollama.generate("Tu prompt aquí")
embeddings = ollama.embed("Texto a vectorizar")

# Procesamiento de texto
tokens = text.count_tokens(texto)
chunks = text.create_chunks(texto, max_tokens=1000)
```

## 🔧 Arquitectura

### Patrón de Diseño
- **Factory Pattern**: `create_app()` para crear instancias Flask
- **Singleton Pattern**: Servicios compartidos (OllamaService, TextProcessor)
- **Template Method**: BaseWorker para workers especializados
- **Strategy Pattern**: Procesadores de documentos intercambiables

### Módulos

#### Core
Contiene la funcionalidad base: configuración, base de datos, logging y excepciones.

#### Services
Servicios reutilizables: Ollama, SOAP, proxies, colas y procesamiento de texto.

#### API
Blueprints Flask organizados por dominio funcional.

#### Workers
Workers para tareas de larga duración con Playwright.

## 🐛 Desarrollo

### Agregar nuevo endpoint

1. Crear blueprint en `api/nuevo_endpoint.py`:
```python
from flask import Blueprint, jsonify

nuevo_bp = Blueprint('nuevo', __name__, url_prefix='/api/nuevo')

@nuevo_bp.route('/accion', methods=['POST'])
def accion():
    return jsonify({'status': 'ok'})
```

2. Agregar a `api/__init__.py`:
```python
from .nuevo_endpoint import nuevo_bp
ALL_BLUEPRINTS.append(nuevo_bp)
```

### Agregar nuevo worker

1. Heredar de `BaseWorker`:
```python
from workers.base import BaseWorker

class MiWorker(BaseWorker):
    async def process_item(self, item):
        # Lógica de procesamiento
        pass
```

### Ejecutar tests
```bash
pytest tests/ -v
```

### Debug
```bash
# Con debugpy
python -m debugpy --listen 5678 app.py
```

## 📄 Licencia

Proyecto interno - Uso restringido.
