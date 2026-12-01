# MONO STUDIO — Contexto del Proyecto y Registro de Cambios

> Este documento sirve como **contexto técnico y bitácora de cambios** para desarrolladores y asistentes de IA que trabajen en este repositorio.

---

## 1. Visión General

Este repositorio contiene el backend stateless de MONO STUDIO. FastAPI agrega señales de YouTube, Reddit, Hacker News y Wikipedia, analiza resultados con proveedores de IA y prepara contexto factual del canal. La autenticación y la persistencia de usuarios/proyectos viven en Supabase y el frontend; este servicio no tiene base de datos propia ni guarda claves o tokens enviados en las solicitudes.

## 2. Stack Tecnológico

- Python 3.13+, FastAPI, Pydantic, `httpx` asíncrono y `python-dotenv`.
- YouTube Data API v3 para videos, metadatos de canal, comentarios públicos y subtítulos OAuth cuando YouTube los autoriza.
- Proveedores de IA: OpenAI-compatible (OpenAI, DeepSeek, Groq, NVIDIA NIM), Anthropic y Gemini.
- Despliegue Docker/Azure App Service. Un push a `main` inicia el workflow `main_cubica.yml` y despliega a Azure `Cubica` Production.

## 3. Estructura de Archivos

```text
├── main.py                       # FastAPI, validación de solicitudes y endpoints /api/*
├── requirements.txt              # Dependencias del servicio
├── services/
│   ├── ai_providers.py            # Prompts, grounding, análisis, anti-repetición y proveedores IA
│   ├── external_apis.py           # Reddit, Hacker News, Wikipedia y YouTube Suggest
│   └── youtube.py                 # YouTube Data API v3 y análisis de canal
├── tests/
│   ├── test_ai_providers.py       # Prompts, rutas IA y filtro de ideas repetidas
│   └── test_channel_context.py    # OAuth, cobertura, comentarios y subtítulos
├── Dockerfile
├── .env.example
└── .github/workflows/main_cubica.yml
```

## 4. Endpoints API

- `GET /api/health` — estado y servicios disponibles.
- `GET /api/niches?region=ES&lang=es` — nichos populares de YouTube y tendencias de Wikipedia.
- `GET /api/topics?q=...&region=ES&lang=es&order=viewCount` — outliers, sugerencias de YouTube, Reddit y Hacker News.
- `POST /api/ai-intent` — responde preguntas conversacionales o crea consultas de investigación; las solicitudes claras de ideas se fuerzan a modo investigación.
- `POST /api/ai-script` — genera un guion estructurado y adaptado a YouTube o TikTok; usa contexto del canal cuando está disponible y pide aclaración si falta el tema.
- `POST /api/ai-analysis` — analiza resultados reales, grounding del canal y exclusión de temas ya publicados.
- `POST /api/channel-context` — metadatos públicos completos recuperables y muestra limitada de comentarios del canal indicado.
- `POST /api/youtube/my-channel-context` — análisis del canal OAuth, comentarios y hasta 20 videos con intentos de recuperar subtítulos.
- `POST /api/test-youtube-key` — valida una clave de YouTube Data API v3.

Las claves de IA y Google OAuth se reciben por solicitud y no se persisten. El token OAuth del canal se usa solo para esa petición y no se registra.

## 5. Variables de Entorno y Ejecución

- `PORT`: puerto HTTP (por defecto `3001`).
- `CORS_ORIGINS`: orígenes permitidos, separados por comas (`*` por defecto).
- `YOUTUBE_API_KEY`: opcional; también puede enviarse por header o payload según endpoint.

Google OAuth para captions usa el scope `https://www.googleapis.com/auth/youtube.force-ssl`. YouTube puede denegar descarga de subtítulos si la identidad no tiene permisos de edición sobre el video. El backend no almacena access/refresh tokens.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m unittest discover -s tests
uvicorn main:app --reload --port 3001
```

---

## 6. Registro de Cambios (Changelog)

### [2026-11-30] — Generación de guiones para YouTube y TikTok
- **Añadido**: `POST /api/ai-script` devuelve hook, título, secciones de narración y notas visuales con validación estructurada.
- **Formato**: El prompt adapta duración y ritmo a YouTube o TikTok; prohíbe inventar hechos y pide aclaración si falta un tema inequívoco.
- **RAG**: Puede adaptar el estilo al contexto del canal sin imponerlo a temas no relacionados ni repetir videos publicados.
- **Pruebas**: Se cubren formato TikTok, aclaración ante tema ausente y validación de duración.

### [2026-11-30] — Estudio de canal, grounding y prevención de ideas repetidas
- **Análisis del canal**: `/api/channel-context` y `/api/youtube/my-channel-context` incluyen todos los metadatos públicos recuperables, una muestra de comentarios de hasta 100 videos y cobertura explícita. OAuth intenta descargar subtítulos de hasta 20 videos representativos cuando la cuenta tiene permisos; el scope usado es `youtube.force-ssl`.
- **RAG**: el prompt selecciona títulos, comentarios y fragmentos de subtítulos pertinentes a la consulta. Indica límites de las muestras y no permite inferir hechos fuera de los datos proporcionados.
- **Ideas originales**: se comparan título, enfoque y palabras clave propuestas con los títulos ya publicados; se descartan variaciones de nombre del mismo juego/franquicia, incluyendo alias comunes como `CoD`/`Call of Duty`.
- **Intención**: las solicitudes explícitas de ideas fuerzan `mode: research`; el backend rechaza una respuesta conversacional fuera de modo aunque el modelo la genere.
- **Contexto conversacional**: «Hola» se responde localmente, sin enviar contexto de canal al proveedor. Las preguntas generales tampoco incluyen el corpus del canal; solo las solicitudes sobre el canal o de nuevas ideas reciben contexto RAG.
- **Pruebas**: se añadieron tests para análisis de canal, OAuth, comentarios/subtítulos, forzado de investigación y filtrado de temas repetidos.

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

1. Este repositorio es el backend independiente; `main.py` está en la raíz y se inicia con `uvicorn main:app`.
2. No añadir persistencia de claves de IA ni tokens OAuth. El servicio debe seguir stateless.
3. Las ideas sugeridas deben contrastarse con el historial publicado; si las únicas opciones repiten un tema, devolver cero oportunidades en vez de renombrarlas.
4. Al añadir endpoints, variables de entorno o límites de muestreo, actualizar las secciones correspondientes y el changelog.
