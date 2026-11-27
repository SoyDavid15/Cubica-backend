# MONO STUDIO — Backend (FastAPI)

API REST en Python con **FastAPI** para agregación de datos de nichos y tendencias (YouTube Data API v3, YouTube Suggest, Reddit, Hacker News y Wikipedia).

La autenticación de usuarios y la persistencia de proyectos viven en **Supabase** desde el frontend.

## Desarrollo local
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload --port 3001
```
Documentación interactiva: `http://localhost:3001/docs`

## Despliegue en Azure / Render / Railway
Incluye `Dockerfile` listo para desplegar sin base de datos adicional. Solo configura `PORT` (o `WEBSITES_PORT=3001` en Azure) y `CORS_ORIGINS`.
