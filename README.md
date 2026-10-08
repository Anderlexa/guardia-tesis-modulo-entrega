# GUARDIA TIC

Modulo local para analisis semantico de clips de videovigilancia urbana. El sistema recibe videos cortos, selecciona fotogramas representativos, genera un collage numerado, ejecuta inferencia con el proveedor configurado y presenta el resultado en una HMI web.

## Componentes

- `backend/`: API local y servicios de analisis.
- `frontend/`: interfaz web de operador y evaluacion.
- `core/`: contratos, taxonomia y normalizacion.
- `video_pipeline/`: extraccion de frames, flujo optico y collage.
- `ai_clients/`: integraciones de inferencia.
- `evaluation/`: ejecucion y metricas por lote.
- `semantic_evaluation/`: soporte de evaluacion humana.
- `data/`: datos y artefactos incluidos para ejecucion local.
- `figures/` y `resultados/`: salidas usadas por el modulo.

## Arranque local

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-db.txt
copy .env.example .env
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Abrir:

```text
http://127.0.0.1:8000
```

## Configuracion

El archivo `.env` define el proveedor activo y las credenciales locales. Para ejecucion con Gemini se requiere `GEMINI_API_KEY`. Para inferencia local se deben configurar las variables del backend correspondiente.

## Pruebas

```powershell
pip install -r requirements-dev.txt
python -m pytest tests -q
```

## Datos

El repositorio incluye datos y resultados necesarios para validar el flujo local. Los archivos temporales se generan en `data/temp/` y no forman parte de la entrega.
