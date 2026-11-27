# MONO STUDIO — Backend (FastAPI + PostgreSQL)

API REST en Python con **FastAPI** y **PostgreSQL** para autenticación JWT, gestión de proyectos de video y agregación de datos (YouTube Data API v3, YouTube Suggest, Reddit, Hacker News y Wikipedia).

## Desarrollo local
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
docker compose up -d
uvicorn main:app --reload --port 3001
```
Documentación interactiva: `http://localhost:3001/docs`

## Despliegue en la nube (Docker / Render / Railway)
Incluye `Dockerfile` listo para construir y ejecutar en cualquier plataforma con `PORT` y `DATABASE_URL`.
