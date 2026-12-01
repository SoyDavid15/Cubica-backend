import asyncio
import os
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from services.ai_providers import (
    analyze_search_results,
    analyze_user_intent,
    generate_video_script,
)
from services.external_apis import (
    fetch_hacker_news_topics,
    fetch_reddit_topics,
    fetch_wikipedia_trending,
    fetch_youtube_suggestions,
)
from services.youtube import (
    get_channel_context,
    get_my_channel_context,
    get_youtube_trending_niches,
    search_youtube_niche_topics,
    verify_youtube_api_key,
)

load_dotenv()

app = FastAPI(
    title="MONO Studio API",
    description="Backend FastAPI stateless para descubrimiento de nichos y temas virales en YouTube (YouTube + Reddit + HN + Wikipedia + modelos de IA). La autenticación y persistencia viven en Supabase.",
    version="1.10.1",
)

cors_origins_raw = os.getenv("CORS_ORIGINS", "*").strip()
cors_origins = (
    ["*"]
    if cors_origins_raw == "*"
    else [origin.strip() for origin in cors_origins_raw.split(",") if origin.strip()]
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def resolve_api_key(header_key: str | None) -> str | None:
    cleaned_header = (header_key or "").strip()
    cleaned_env = (os.getenv("YOUTUBE_API_KEY") or "").strip()
    return cleaned_header or cleaned_env or None


class TestKeyRequest(BaseModel):
    apiKey: str = ""


AiProviderLiteral = Literal["openai", "anthropic", "gemini", "deepseek", "groq", "nvidia"]


class AiAnalysisRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=200)
    provider: AiProviderLiteral = "openai"
    apiKey: str = ""
    model: str = Field(default="", max_length=100)
    lang: str = "es"
    region: str = "ES"
    results: dict = Field(default_factory=dict)
    userGoal: str = Field(default="", max_length=500)
    channelContext: dict | None = None


class AiChatHistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class AiIntentRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=500)
    provider: AiProviderLiteral = "openai"
    apiKey: str = ""
    model: str = Field(default="", max_length=100)
    lang: str = "es"
    region: str = "ES"
    channelContext: dict | None = None
    history: list[AiChatHistoryMessage] = Field(default_factory=list, max_length=12)
    forceResearch: bool = False


class AiScriptRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=500)
    platform: Literal["youtube", "tiktok"] = "youtube"
    provider: AiProviderLiteral = "openai"
    apiKey: str = ""
    model: str = Field(default="", max_length=100)
    lang: str = "es"
    channelContext: dict | None = None
    history: list[AiChatHistoryMessage] = Field(default_factory=list, max_length=12)


class ChannelContextRequest(BaseModel):
    channel: str = Field(..., min_length=1, max_length=300)
    apiKey: str = ""


class MyChannelContextRequest(BaseModel):
    accessToken: str = Field(..., min_length=1, max_length=4096)
    channelId: str | None = Field(default=None, max_length=100)


@app.get("/api/health")
async def health():
    return {
        "ok": True,
        "backend": "fastapi",
        "auth": "supabase-auth",
        "database": "supabase",
        "hasEnvYouTubeKey": bool((os.getenv("YOUTUBE_API_KEY") or "").strip()),
        "apis": [
            "youtube-data-v3",
            "youtube-suggest",
            "reddit",
            "hacker-news",
            "wikipedia",
            "ai-analysis",
            "ai-intent",
            "ai-script",
            "channel-context",
            "connected-channel-context",
        ],
    }


@app.post("/api/channel-context")
async def channel_context(payload: ChannelContextRequest):
    """Analiza un canal de YouTube (URL, @handle o ID) y devuelve contexto de contenido.

    El campo `about` contiene agregados y evidencia de todos los metadatos públicos
    obtenidos. La cobertura y las métricas no disponibles se declaran explícitamente.
    """
    api_key = (payload.apiKey or "").strip() or (os.getenv("YOUTUBE_API_KEY") or "").strip()
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail="Configura tu YouTube Data API v3 Key en Ajustes para analizar tu canal.",
        )

    result = await get_channel_context(payload.channel.strip(), api_key)
    if result.get("error"):
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@app.post("/api/youtube/my-channel-context")
async def my_channel_context(payload: MyChannelContextRequest):
    """Conecta el canal propio mediante OAuth sin requerir una API key."""
    access_token = payload.accessToken.strip()
    if not access_token:
        raise HTTPException(
            status_code=400, detail="El access token de Google es obligatorio."
        )
    result = await get_my_channel_context(access_token, payload.channelId)
    if result.get("error"):
        raise HTTPException(
            status_code=result.get("statusCode", 400), detail=result["error"]
        )
    return result


@app.get("/api/niches")
async def get_niches(
    region: str = Query(default="ES"),
    lang: str = Query(default="es"),
    x_youtube_api_key: str | None = Header(default=None),
):
    api_key = resolve_api_key(x_youtube_api_key)
    yt_data, wiki_trending = await asyncio.gather(
        get_youtube_trending_niches(region.upper(), api_key),
        fetch_wikipedia_trending(lang.lower()),
    )
    return {**yt_data, "wikiTrending": wiki_trending}


@app.post("/api/ai-analysis")
async def ai_analysis(payload: AiAnalysisRequest):
    """Analiza los resultados reales de una búsqueda y propone sobre qué hablar.

    El frontend envía los resultados ya obtenidos (outliers de YouTube, Reddit,
    Hacker News y sugerencias). La clave del proveedor llega desde el frontend
    (guardada por el usuario en Supabase); el backend es stateless y no la
    persiste. El campo `model` permite elegir la versión del modelo del
    proveedor y `lang` fuerza el idioma de la respuesta.
    """
    query = payload.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail='El campo "query" es obligatorio.')

    api_key = payload.apiKey.strip()
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail=f"Configura tu clave de IA ({payload.provider}) en Ajustes → Modelos de IA.",
        )

    try:
        analysis, model = await analyze_search_results(
            payload.provider,
            api_key,
            payload.model,
            query,
            payload.region.upper(),
            payload.lang.lower(),
            payload.results,
            payload.userGoal,
            payload.channelContext,
        )
        return {
            "query": query,
            "provider": payload.provider,
            "model": model,
            "lang": payload.lang.lower(),
            **analysis,
        }
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=502,
            detail=f"Error inesperado analizando resultados con IA: {exc}",
        )


@app.post("/api/ai-intent")
async def ai_intent(payload: AiIntentRequest):
    """Responde una conversación general o prepara una investigación de oportunidades."""
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail='El campo "message" es obligatorio.')

    api_key = payload.apiKey.strip()
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail=f"Configura tu clave de IA ({payload.provider}) en Ajustes → Modelos de IA.",
        )

    try:
        intent, model = await analyze_user_intent(
            payload.provider,
            api_key,
            payload.model,
            message,
            payload.region.upper(),
            payload.lang.lower(),
            payload.channelContext,
            [item.model_dump() for item in payload.history],
            payload.forceResearch,
        )
        return {
            "provider": payload.provider,
            "model": model,
            **intent,
        }
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=502,
            detail=f"Error inesperado interpretando tu petición con IA: {exc}",
        )


@app.post("/api/ai-script")
async def ai_script(payload: AiScriptRequest):
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail='El campo "message" es obligatorio.')

    api_key = payload.apiKey.strip()
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail=f"Configura tu clave de IA ({payload.provider}) en Ajustes → Modelos de IA.",
        )

    try:
        script, model = await generate_video_script(
            payload.provider,
            api_key,
            payload.model,
            message,
            payload.platform,
            payload.lang.lower(),
            payload.channelContext,
            [item.model_dump() for item in payload.history],
        )
        return {
            "provider": payload.provider,
            "model": model,
            "platform": payload.platform,
            **script,
        }
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=502,
            detail=f"Error inesperado generando el guion: {exc}",
        )


@app.get("/api/topics")
async def get_topics(
    q: str = Query(..., min_length=1),
    region: str = Query(default="ES"),
    lang: str = Query(default="es"),
    order: Literal["relevance", "viewCount", "date"] = Query(default="viewCount"),
    x_youtube_api_key: str | None = Header(default=None),
):
    query = q.strip()
    if not query:
        raise HTTPException(status_code=400, detail='El parámetro "q" es obligatorio.')

    api_key = resolve_api_key(x_youtube_api_key)
    youtube, suggestions, reddit, hacker_news = await asyncio.gather(
        search_youtube_niche_topics(query, region.upper(), order, api_key),
        fetch_youtube_suggestions(query, lang.lower()),
        fetch_reddit_topics(query),
        fetch_hacker_news_topics(query),
    )

    return {
        "query": query,
        "youtube": youtube,
        "suggestions": suggestions,
        "reddit": reddit,
        "hackerNews": hacker_news,
    }


@app.post("/api/test-youtube-key")
async def test_youtube_key(payload: TestKeyRequest):
    api_key = payload.apiKey.strip()
    if not api_key:
        return JSONResponse(
            status_code=400, content={"valid": False, "message": "Clave vacía."}
        )
    try:
        valid, _status, message = await verify_youtube_api_key(api_key)
        if valid:
            return {"valid": True, "message": message}
        return JSONResponse(
            status_code=400, content={"valid": False, "message": message}
        )
    except Exception as exc:
        return JSONResponse(
            status_code=500, content={"valid": False, "message": str(exc)}
        )
