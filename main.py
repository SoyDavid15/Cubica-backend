import asyncio
import os
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from services.external_apis import (
    fetch_hacker_news_topics,
    fetch_reddit_topics,
    fetch_wikipedia_trending,
    fetch_youtube_suggestions,
)
from services.youtube import (
    get_youtube_trending_niches,
    search_youtube_niche_topics,
    verify_youtube_api_key,
)

load_dotenv()

app = FastAPI(
    title="MONO Studio API",
    description="Backend FastAPI stateless para descubrimiento de nichos y temas virales en YouTube. La autenticación y persistencia viven en Supabase.",
    version="1.2.0",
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
        ],
    }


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
