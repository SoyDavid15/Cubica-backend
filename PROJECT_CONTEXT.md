# MONO STUDIO — Contexto del Proyecto y Registro de Cambios

> Este documento sirve como **contexto técnico y bitácora de cambios** para desarrolladores y asistentes de IA que trabajen en este repositorio.

---

## 1. Visión General

**MONO STUDIO** es una aplicación web minimalista en blanco y negro diseñada para asistir en el flujo completo de creación de videos para YouTube:
1. **Explorador de Nichos**: Descubrimiento de categorías con tracción en YouTube (`chart=mostPopular`) cruzado con tendencias en vivo de Wikipedia.
2. **Temas Populares & Outliers**: Búsqueda por nicho que calcula el **Outlier Score** (`vistas / suscriptores`) y **vistas/día** en YouTube, combinado con **YouTube Autocomplete**, **Reddit** y **Hacker News**.
3. **Flujo de Creación (Pipeline)**: Tablero Kanban (`Idea` → `Investigación` → `Guion` → `Grabación / Ed.` → `Publicado`) con estudio lateral (fórmulas de títulos CTR, concepto de miniatura, guion con contador de palabras/duración estimada y checklist de publicación).
4. **Autenticación y Persistencia por Usuario**: Registro/login con JWT y base de datos **PostgreSQL**.

---

## 2. Stack Tecnológico

- **Frontend**: React 19 / TypeScript, Vite, `lucide-react`, CSS puro con variables (`src/index.css`) en estética estrictamente monocromática (tema Claro/Papel y Oscuro/Obsidiana).
- **Backend principal**: Python 3.13 + **FastAPI** (`backend/`), `uvicorn`, `httpx` (asíncrono), `SQLAlchemy` + `psycopg[binary]` (PostgreSQL), `bcrypt` + `PyJWT` (autenticación).
- **Backend legado (alternativo)**: Node.js + Express (`server/`), mantenido inicialmente antes de migrar a FastAPI.
- **Base de datos**: PostgreSQL 16 (local vía `docker-compose.yml` o en la nube vía `DATABASE_URL`).

---

## 3. Estructura de Archivos

```text
├── index.html                        # Punto de entrada HTML (fuentes Inter & JetBrains Mono)
├── package.json                      # Scripts npm ("dev" corre FastAPI + Vite en paralelo)
├── tsconfig.json                     # Configuración TypeScript (src y server)
├── vite.config.ts                    # Proxy /api -> http://localhost:3001
├── docker-compose.yml                # Servicio PostgreSQL 16 local (puerto 5432)
├── .env.example                      # Variables de entorno requeridas/opcionales
├── PROJECT_CONTEXT.md                # Este archivo (contexto + changelog)
│
├── backend/                          # Backend activo en Python (FastAPI)
│   ├── requirements.txt              # Dependencias Python (FastAPI, SQLAlchemy, psycopg, bcrypt, PyJWT, httpx)
│   ├── main.py                       # App FastAPI, CORS, lifespan (create_all) y rutas /api/*
│   ├── database.py                   # Engine SQLAlchemy, normalización de DATABASE_URL y get_db()
│   ├── models.py                     # Modelos ORM: User y VideoProjectDB
│   ├── auth.py                       # Hash bcrypt, creación/validación JWT y get_current_user()
│   └── services/
│       ├── youtube.py                # YouTube Data API v3 + cálculo de Outlier Score + fallback Demo
│       └── external_apis.py          # YouTube Suggest, Reddit JSON, Hacker News Algolia, Wikipedia Pageviews
│
├── src/                              # Frontend React + TypeScript
│   ├── main.tsx                      # Montaje de React
│   ├── vite-env.d.ts                 # Tipos de cliente Vite
│   ├── types.ts                      # Interfaces compartidas (AuthUser, NicheSummary, VideoOutlier, VideoProject, etc.)
│   ├── index.css                     # Sistema de diseño B&W (Light/Dark)
│   ├── App.tsx                       # Estado global, sesión JWT, navegación y sincronización con /api/projects
│   └── components/
│       ├── AuthScreen.tsx            # Login / Registro B&W
│       ├── NicheExplorer.tsx         # Vista de Nichos + Pulso Wikipedia
│       ├── TopicFinder.tsx           # Vista de Outliers + Autocomplete + Reddit + Hacker News
│       ├── WorkflowBoard.tsx         # Tablero Kanban + Studio Drawer de guion/miniatura
│       └── SettingsModal.tsx         # Modal para configurar YouTube API Key, región e idioma
│
└── server/                           # Backend inicial en Node/Express (reemplazado por backend/ FastAPI)
    ├── index.ts
    └── services/
        ├── youtube.ts
        └── externalApis.ts
```

---

## 4. Base de Datos y Endpoints API

### Tablas PostgreSQL (`backend/models.py`)
- **`users`**: `id`, `name`, `email` (unique), `hashed_password`, `created_at`.
- **`video_projects`**: `id` (string PK), `user_id` (FK -> `users.id`, `ON DELETE CASCADE`), `title`, `niche`, `stage`, `source_label`, `source_url`, `hook`, `script_body`, `thumbnail_concept`, `thumbnail_text`, `checklist_json`, `created_at`, `updated_at`.

### Endpoints (`backend/main.py`)
- `GET /api/health` — Estado del servidor FastAPI, conexión a PostgreSQL (`dbConnected`) y APIs activas.
- `POST /api/auth/register` — Registro de usuario; devuelve `{ token, user }`.
- `POST /api/auth/login` — Inicio de sesión; devuelve `{ token, user }`.
- `GET /api/auth/me` — Usuario autenticado actual (requiere `Authorization: Bearer <token>`).
- `GET /api/projects` — Lista proyectos del usuario autenticado.
- `POST /api/projects` — Crea un proyecto en PostgreSQL.
- `PUT /api/projects/{project_id}` — Actualiza proyecto del usuario.
- `DELETE /api/projects/{project_id}` — Elimina proyecto del usuario.
- `GET /api/niches?region=ES&lang=es` — Nichos populares en YouTube (o Demo sin API Key) + Wikipedia Trending.
- `GET /api/topics?q=...&region=ES&lang=es&order=viewCount` — Videos Outliers + YouTube Suggest + Reddit + Hacker News.
- `POST /api/test-youtube-key` — Verifica validez de una YouTube Data API v3 Key.

*(Nota: Las rutas de YouTube aceptan la clave vía header `x-youtube-api-key` desde el frontend o `YOUTUBE_API_KEY` en `.env`.)*

---

## 5. Variables de Entorno y Ejecución

Variables en `.env` (ver `.env.example`):
- `DATABASE_URL`: Cadena de conexión PostgreSQL (por defecto `postgresql+psycopg://postgres:postgres@localhost:5432/mono_studio`).
- `JWT_SECRET`: Secreto para firmar tokens JWT (`HS256`).
- `JWT_EXPIRE_HOURS`: Duración del token en horas (por defecto `168`).
- `YOUTUBE_API_KEY`: Opcional; también configurable desde la UI en **APIs**.
- `PORT`: Puerto del backend (`3001`).

Comandos clave:
```bash
# 1. Instalar dependencias Python (si se actualizó requirements.txt)
backend\.venv\Scripts\pip.exe install -r backend\requirements.txt

# 2. Levantar PostgreSQL local con Docker (opcional)
docker compose up -d

# 3. Ejecutar Backend FastAPI (3001) + Frontend Vite (5173)
npm run dev

# 4. Compilar frontend para producción
npm run build
```

---

## 6. Registro de Cambios (Changelog)

### [2026-11-30] — Versión 1.7.1: Asistente, NVIDIA NIM y corrección de Gemini
- **Sincronizado**: Versión actual del backend raíz con `POST /api/channel-context`, `POST /api/ai-intent`, contexto de canal y análisis personalizado por petición del creador.
- **Añadido**: NVIDIA NIM como proveedor OpenAI-compatible y pruebas unitarias para las respuestas de Gemini.
- **Corregido**: Gemini ya no recibe límites pequeños de tokens compartidos con el razonamiento; se configura `thinkingLevel`, se reintentan errores temporales (`408`, `429`, `5xx`) y se devuelven mensajes claros ante `503 UNAVAILABLE`, respuestas vacías o JSON truncado.
- **Verificado**: 5 pruebas unitarias, compilación Python y validación de endpoints sin consumir APIs externas.

### [2026-11-29] — Versión 1.4.1: Modelos de IA actualizados a los más recientes
- **Actualizado**: `services/ai_providers.py` — `DEFAULT_MODELS` con los modelos más recientes (nov 2026): OpenAI `gpt-6.2-sol` (serie GPT-6), Anthropic `claude-sonnet-5-5` (generación Claude 5.5), Google `gemini-4-hydrogen` (Gemini 4; `gemini-2.0-flash` ya está apagado y 2.5 se redirige desde el 1-dic-2026), DeepSeek `deepseek-flash` (V4.1; `deepseek-chat` renombrado) y Groq `openai/gpt-oss-120b`.
- **Nota**: El frontend envía siempre un modelo válido de su catálogo (`src/lib/aiModels.ts`); estos defaults son respaldo si llega vacío o desconocido.

### [2026-11-28] — Versión 1.4.0: Análisis de resultados de búsqueda con modelos de IA
- **Añadido**: `services/ai_providers.py` — analiza los resultados REALES de una búsqueda (outliers de YouTube, Reddit, Hacker News y sugerencias) y propone sobre qué hablar: `summary`, `opportunities` (con `evidence` citando el dato real que respalda cada propuesta), `gaps` y `keywords`.
- **Añadido**: Endpoint `POST /api/ai-analysis` — recibe `{query, provider, apiKey, model, lang, region, results}`; la clave viaja desde el frontend (guardada por el usuario en Supabase), el backend sigue siendo stateless.
- **Añadido**: Soporte de 5 proveedores: OpenAI, Anthropic (Claude), Google Gemini, DeepSeek y Groq; **parámetro `model`** para que el usuario elija la versión del modelo (con default por proveedor) y **`lang`** que fuerza el idioma de toda la respuesta (p. ej. español).
- **Actualizado**: `/api/health` lista `ai-analysis`; descripción y versión de la app (1.4.0).
- **Verificado**: TestClient — `GET /api/health` 200 con `ai-analysis`; `/api/ai-analysis` sin clave responde 400; proveedor inválido responde 422.

### [2026-11-28] — Versión 1.2.1: Push a main y alineación con versión verificada
- **Actualizado**: `main.py` — `/api/health` alineado con la versión verificada del proyecto raíz (`auth: supabase-auth` y campo `database: supabase`).
- **Push**: Commits de eliminación de SQL-auth y sincronización subidos a `origin/main` (dispara deploy automático de Azure App Service "Cubica" vía workflow `main_cubica.yml`).

### [2026-11-27] — Versión 1.2.0: Migración de Login y BD a Supabase
- **Eliminado**: Sistema propio de login SQL/JWT (`database.py`, `models.py`, `auth.py`, `docker-compose.yml` y rutas `/api/auth/*` y `/api/projects` del backend FastAPI).
- **Añadido**: `src/lib/supabase.ts` y `supabase_schema.sql` en el frontend para autenticación (`Supabase Auth`) y persistencia de `video_projects` con Row Level Security (RLS) en Supabase.
- **Actualizado**: `mono-studio-backend` simplificado a servidor stateless de agregación de APIs (YouTube Data v3, Suggest, Reddit, Hacker News, Wikipedia).

### [2026-11-27] — Versión 1.1.1: Refinamiento Visual Minimalista y Bordes Semi-Redondeados
- **Actualizado**: `src/index.css` incorporando tokens `--radius-sm` (`6px`), `--radius-md` (`10px`) y `--radius-lg` (`14px`), mayor aire entre secciones, bordes más suaves (`#eaeaea` / `#222222`), navegación tipo segmento y desenfoque sutil en modales/drawers.
- **Actualizado**: `src/components/AuthScreen.tsx`, `src/components/WorkflowBoard.tsx` y `src/App.tsx` para aplicar bordes semi-redondeados consistentes en tarjetas, alertas, checklists y notificaciones.

### [2026-11-27] — Versión 1.1.0: Autenticación y Persistencia en PostgreSQL
- **Añadido**: `backend/database.py` con SQLAlchemy y normalización automática de `DATABASE_URL` para `psycopg` (PostgreSQL).
- **Añadido**: `backend/models.py` con tablas `users` y `video_projects`.
- **Añadido**: `backend/auth.py` con hashing `bcrypt`, tokens JWT (`PyJWT`) y dependencia `get_current_user`.
- **Añadido**: `docker-compose.yml` con PostgreSQL 16 Alpine para desarrollo local.
- **Actualizado**: `backend/main.py` con `lifespan` para crear tablas, endpoints `/api/auth/*`, CRUD `/api/projects` y verificación `dbConnected` en `/api/health`.
- **Actualizado**: `backend/requirements.txt` incorporando `sqlalchemy`, `psycopg[binary]`, `bcrypt` y `PyJWT`.
- **Añadido**: `src/components/AuthScreen.tsx` con interfaz de login/registro minimalista en blanco y negro.
- **Actualizado**: `src/types.ts` y `src/App.tsx` para manejar sesión JWT en `localStorage` (`mono_yt_token_v1`), cerrar sesión y sincronizar proyectos con PostgreSQL en lugar de solo `localStorage`.

### [2026-11-27] — Versión 1.0.1: Migración de Backend a Python (FastAPI)
- **Añadido**: Carpeta `backend/` con `main.py`, `services/youtube.py`, `services/external_apis.py`, `requirements.txt` y entorno virtual `backend/.venv`.
- **Actualizado**: `package.json` para que `npm run server` y `npm run dev` ejecuten `uvicorn` (`backend/main.py`) en el puerto `3001` (manteniendo `server:node` como respaldo).
- **Verificado**: Endpoints `/api/health`, `/api/niches` y `/api/topics` validados mediante `TestClient` de FastAPI.

### [2026-11-27] — Versión 1.0.0: Creación Inicial de MONO STUDIO
- **Añadido**: Proyecto Vite + React + TypeScript (`package.json`, `tsconfig.json`, `vite.config.ts`, `index.html`).
- **Añadido**: Sistema de diseño monocromático en `src/index.css` con soporte para modo claro y oscuro en B&W.
- **Añadido**: Componentes principales `NicheExplorer.tsx`, `TopicFinder.tsx`, `WorkflowBoard.tsx`, `SettingsModal.tsx` y `App.tsx`.
- **Añadido**: Primer backend agregador en Node/Express (`server/`) con soporte para YouTube Data API v3, YouTube Suggest, Reddit, Hacker News y Wikipedia.

---

## 7. Notas para Futuras IAs / Desarrolladores

1. **Mantener la estética**: Cualquier nuevo componente debe respetar estrictamente la paleta blanco/negro (`var(--bg)`, `var(--fg)`, `var(--border)`, `var(--invert-bg)`), bordes de `1px` y tipografía `Inter` / `JetBrains Mono` sin colores saturados ni sombras difuminadas.
2. **Backend activo**: El backend oficial del proyecto es `backend/` (FastAPI). La carpeta `server/` es legado de la v1.0.0 y no se ejecuta con `npm run dev`.
3. **Actualización de este archivo**: Cada vez que se agreguen endpoints, tablas, variables de entorno o componentes nuevos, actualizar las secciones correspondientes y añadir una entrada en la sección **6. Registro de Cambios**.
