import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from auth import create_access_token, get_current_user, hash_password, verify_password
from database import Base, engine, get_db
from models import User, VideoProjectDB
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


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        Base.metadata.create_all(bind=engine)
    except Exception as exc:
        print(f"[MONO API] Aviso: No se pudo inicializar PostgreSQL al arrancar: {exc}")
    yield


app = FastAPI(
    title="MONO Studio API",
    description="Backend FastAPI + PostgreSQL para descubrimiento de nichos, temas virales y flujo de creación en YouTube.",
    version="1.1.0",
    lifespan=lifespan,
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


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class ProjectChecklist(BaseModel):
    hookValidated: bool = False
    thumbnailReady: bool = False
    chaptersAdded: bool = False
    tagsOptimized: bool = False


class ProjectPayload(BaseModel):
    id: str | None = None
    title: str = Field(..., min_length=1, max_length=300)
    niche: str = Field(default="General", max_length=120)
    stage: Literal["idea", "research", "script", "production", "published"] = "idea"
    sourceLabel: str = Field(default="Manual", max_length=120)
    sourceUrl: str | None = None
    hook: str = ""
    scriptBody: str = ""
    thumbnailConcept: str = ""
    thumbnailText: str = ""
    checklist: ProjectChecklist = Field(default_factory=ProjectChecklist)


def _serialize_project(row: VideoProjectDB) -> dict:
    try:
        checklist = json.loads(row.checklist_json or "{}")
    except Exception:
        checklist = {}
    return {
        "id": row.id,
        "title": row.title,
        "niche": row.niche,
        "stage": row.stage,
        "sourceLabel": row.source_label,
        "sourceUrl": row.source_url,
        "hook": row.hook,
        "scriptBody": row.script_body,
        "thumbnailConcept": row.thumbnail_concept,
        "thumbnailText": row.thumbnail_text,
        "checklist": {
            "hookValidated": bool(checklist.get("hookValidated", False)),
            "thumbnailReady": bool(checklist.get("thumbnailReady", False)),
            "chaptersAdded": bool(checklist.get("chaptersAdded", False)),
            "tagsOptimized": bool(checklist.get("tagsOptimized", False)),
        },
        "createdAt": row.created_at.isoformat(),
        "updatedAt": row.updated_at.isoformat(),
    }


@app.get("/api/health")
async def health(db: Session = Depends(get_db)):
    db_connected = False
    try:
        db.execute(text("SELECT 1"))
        db_connected = True
    except Exception:
        db_connected = False

    return {
        "ok": True,
        "backend": "fastapi",
        "database": "postgresql",
        "dbConnected": db_connected,
        "hasEnvYouTubeKey": bool((os.getenv("YOUTUBE_API_KEY") or "").strip()),
        "apis": [
            "youtube-data-v3",
            "youtube-suggest",
            "reddit",
            "hacker-news",
            "wikipedia",
        ],
    }


@app.post("/api/auth/register")
async def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Correo electrónico inválido.")

    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(
            status_code=409, detail="Ya existe una cuenta con ese correo."
        )

    user = User(
        name=payload.name.strip(),
        email=email,
        hashed_password=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, user.email)
    return {
        "token": token,
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
        },
    }


@app.post("/api/auth/login")
async def login(payload: LoginRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Correo o contraseña incorrectos.",
        )

    token = create_access_token(user.id, user.email)
    return {
        "token": token,
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
        },
    }


@app.get("/api/auth/me")
async def me(current_user: User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "name": current_user.name,
        "email": current_user.email,
    }


@app.get("/api/projects")
async def list_projects(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(VideoProjectDB)
        .filter(VideoProjectDB.user_id == current_user.id)
        .order_by(VideoProjectDB.updated_at.desc())
        .all()
    )
    return [_serialize_project(r) for r in rows]


@app.post("/api/projects")
async def create_project(
    payload: ProjectPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    proj_id = payload.id or f"proj-{int(now.timestamp() * 1000)}"
    row = VideoProjectDB(
        id=proj_id,
        user_id=current_user.id,
        title=payload.title.strip(),
        niche=payload.niche.strip() or "General",
        stage=payload.stage,
        source_label=payload.sourceLabel.strip() or "Manual",
        source_url=payload.sourceUrl,
        hook=payload.hook,
        script_body=payload.scriptBody,
        thumbnail_concept=payload.thumbnailConcept,
        thumbnail_text=payload.thumbnailText,
        checklist_json=json.dumps(payload.checklist.model_dump()),
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _serialize_project(row)


@app.put("/api/projects/{project_id}")
async def update_project(
    project_id: str,
    payload: ProjectPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = (
        db.query(VideoProjectDB)
        .filter(
            VideoProjectDB.id == project_id,
            VideoProjectDB.user_id == current_user.id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")

    row.title = payload.title.strip()
    row.niche = payload.niche.strip() or "General"
    row.stage = payload.stage
    row.source_label = payload.sourceLabel.strip() or "Manual"
    row.source_url = payload.sourceUrl
    row.hook = payload.hook
    row.script_body = payload.scriptBody
    row.thumbnail_concept = payload.thumbnailConcept
    row.thumbnail_text = payload.thumbnailText
    row.checklist_json = json.dumps(payload.checklist.model_dump())
    row.updated_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(row)
    return _serialize_project(row)


@app.delete("/api/projects/{project_id}")
async def delete_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = (
        db.query(VideoProjectDB)
        .filter(
            VideoProjectDB.id == project_id,
            VideoProjectDB.user_id == current_user.id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")

    db.delete(row)
    db.commit()
    return {"deleted": True, "id": project_id}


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
