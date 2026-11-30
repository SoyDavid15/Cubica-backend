import asyncio
import html
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any
from urllib.parse import quote

import httpx

TIMEOUT = 12.0
COMMENT_VIDEO_SAMPLE_LIMIT = 100
COMMENT_SAMPLE_PER_VIDEO = 20
CAPTION_VIDEO_SAMPLE_LIMIT = 20

DEMO_NICHES: list[dict[str, Any]] = [
    {
        "id": "ai-automation",
        "name": "IA & Automatización",
        "query": "inteligencia artificial automatizacion",
        "avgViews": 148000,
        "engagementRate": 6.4,
        "competition": "Media",
        "momentum": "Viral",
        "topKeywords": [
            "agentes ia",
            "n8n",
            "flujos automaticos",
            "chatgpt productividad",
            "sin codigo",
        ],
        "sampleCount": 18,
    },
    {
        "id": "personal-finance",
        "name": "Finanzas & Inversión",
        "query": "finanzas personales inversion",
        "avgViews": 92000,
        "engagementRate": 5.1,
        "competition": "Alta",
        "momentum": "Estable",
        "topKeywords": [
            "etfs",
            "interes compuesto",
            "ahorro",
            "errores financieros",
            "libertad financiera",
        ],
        "sampleCount": 24,
    },
    {
        "id": "productivity-systems",
        "name": "Productividad & Sistemas",
        "query": "productividad notion obsidian",
        "avgViews": 76000,
        "engagementRate": 5.9,
        "competition": "Media",
        "momentum": "Subiendo",
        "topKeywords": [
            "segundo cerebro",
            "notion",
            "habitos",
            "deep work",
            "gestion tiempo",
        ],
        "sampleCount": 15,
    },
    {
        "id": "tech-reviews",
        "name": "Tecnología Minimalista",
        "query": "setup minimalista tecnologia",
        "avgViews": 115000,
        "engagementRate": 4.8,
        "competition": "Alta",
        "momentum": "Estable",
        "topKeywords": [
            "desk setup",
            "accesorios",
            "reviews honestas",
            "edicion video",
            "hardware",
        ],
        "sampleCount": 20,
    },
    {
        "id": "documentary-essays",
        "name": "Videoensayos & Misterio",
        "query": "documental historia misterio",
        "avgViews": 240000,
        "engagementRate": 7.8,
        "competition": "Baja",
        "momentum": "Viral",
        "topKeywords": [
            "historia oculta",
            "casos reales",
            "analisis profundo",
            "cronologia",
            "por que",
        ],
        "sampleCount": 12,
    },
    {
        "id": "indie-dev",
        "name": "Desarrollo & SaaS Indie",
        "query": "crear saas programacion",
        "avgViews": 64000,
        "engagementRate": 6.9,
        "competition": "Baja",
        "momentum": "Subiendo",
        "topKeywords": [
            "build in public",
            "micro saas",
            "react",
            "monetizar app",
            "mvp",
        ],
        "sampleCount": 14,
    },
]

STOP_WORDS = {
    "de", "la", "el", "en", "y", "a", "los", "las", "un", "una", "que", "por",
    "para", "con", "no", "si", "del", "al", "se", "su", "es", "como", "cómo",
    "más", "mas", "esto", "este", "esta", "the", "to", "of", "and", "in", "for",
    "with", "on", "is", "how", "why", "what", "you", "your", "my", "mi", "tu",
}


def _build_demo_videos(query: str) -> list[dict[str, Any]]:
    q = query.strip() or "creación de contenido"
    now = datetime.now(timezone.utc)
    templates = [
        {
            "title": f"Probé {q} durante 30 días y esto pasó con los resultados",
            "channel": "Laboratorio Digital",
            "subs": 18400,
            "views": 214000,
            "likes": 12800,
            "comments": 940,
            "days_ago": 6,
            "tags": [q, "experimento", "resultados", "guia"],
        },
        {
            "title": f"El error #1 que todos cometen al empezar en {q}",
            "channel": "Criterio Minimal",
            "subs": 42000,
            "views": 195000,
            "likes": 9800,
            "comments": 610,
            "days_ago": 11,
            "tags": [q, "errores", "principiantes"],
        },
        {
            "title": f"Cómo construir un sistema real de {q} desde cero (Paso a Paso)",
            "channel": "Arquitectura Práctica",
            "subs": 9500,
            "views": 112000,
            "likes": 7400,
            "comments": 520,
            "days_ago": 4,
            "tags": [q, "tutorial", "sistema", "paso a paso"],
        },
        {
            "title": f"Por qué nadie habla de esta tendencia en {q}",
            "channel": "Señal & Ruido",
            "subs": 67000,
            "views": 310000,
            "likes": 18200,
            "comments": 1430,
            "days_ago": 9,
            "tags": [q, "tendencias", "analisis"],
        },
        {
            "title": f"7 herramientas gratuitas para dominar {q} en menos tiempo",
            "channel": "Flujo Puro",
            "subs": 123000,
            "views": 280000,
            "likes": 14500,
            "comments": 780,
            "days_ago": 14,
            "tags": [q, "herramientas", "gratis", "productividad"],
        },
    ]

    videos: list[dict[str, Any]] = []
    for idx, t in enumerate(templates):
        published_at = (now - timedelta(days=t["days_ago"])).isoformat()
        outlier = round(t["views"] / max(t["subs"], 1000), 2)
        views_per_day = round(t["views"] / max(t["days_ago"], 1))
        videos.append(
            {
                "id": f"demo-{idx}-{abs(hash(q)) % 100000}",
                "title": t["title"],
                "channelTitle": t["channel"],
                "channelSubscribers": t["subs"],
                "views": t["views"],
                "likes": t["likes"],
                "comments": t["comments"],
                "publishedAt": published_at,
                "thumbnail": "",
                "outlierScore": outlier,
                "viewsPerDay": views_per_day,
                "url": f"https://www.youtube.com/results?search_query={quote(t['title'])}",
                "tags": t["tags"],
            }
        )
    return videos


def _extract_top_keywords(titles: list[str]) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    for title in titles:
        cleaned = re.sub(r"[^\w\s]", " ", title.lower())
        for word in cleaned.split():
            if len(word) >= 4 and not word.isdigit() and word not in STOP_WORDS:
                counts[word] += 1
    return [{"word": w, "count": c} for w, c in counts.most_common(12)]


def _days_since(iso_date: str) -> int:
    try:
        dt = datetime.fromisoformat(iso_date.replace("Z", "+00:00"))
        return max(1, (datetime.now(timezone.utc) - dt).days)
    except Exception:
        return 1


async def get_youtube_trending_niches(
    region_code: str = "ES", api_key: str | None = None
) -> dict[str, Any]:
    if not api_key:
        return {
            "mode": "demo",
            "regionCode": region_code,
            "niches": DEMO_NICHES,
            "trendingVideos": _build_demo_videos("tendencias youtube"),
        }

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            videos_url = (
                "https://www.googleapis.com/youtube/v3/videos"
                f"?part=snippet,statistics&chart=mostPopular&regionCode={quote(region_code)}"
                f"&maxResults=25&key={quote(api_key)}"
            )
            cats_url = (
                "https://www.googleapis.com/youtube/v3/videoCategories"
                f"?part=snippet&regionCode={quote(region_code)}&key={quote(api_key)}"
            )
            videos_res, cats_res = await asyncio.gather(
                client.get(videos_url), client.get(cats_url)
            )

            if videos_res.status_code != 200:
                return {
                    "mode": "demo",
                    "regionCode": region_code,
                    "niches": DEMO_NICHES,
                    "trendingVideos": _build_demo_videos("tendencias youtube"),
                    "error": f"YouTube API error ({videos_res.status_code}): {videos_res.text[:180]}",
                }

            videos_json = videos_res.json()
            items = videos_json.get("items", [])

            cats_map: dict[str, str] = {}
            if cats_res.status_code == 200:
                for c in cats_res.json().get("items", []):
                    cats_map[c["id"]] = c["snippet"]["title"]

            channel_ids = list({i["snippet"]["channelId"] for i in items})[:25]
            subs_map: dict[str, int] = {}
            if channel_ids:
                ch_url = (
                    "https://www.googleapis.com/youtube/v3/channels"
                    f"?part=statistics&id={','.join(channel_ids)}&key={quote(api_key)}"
                )
                ch_res = await client.get(ch_url)
                if ch_res.status_code == 200:
                    for ch in ch_res.json().get("items", []):
                        subs_map[ch["id"]] = int(
                            ch.get("statistics", {}).get("subscriberCount", 10000)
                        )

            trending_videos: list[dict[str, Any]] = []
            by_cat: dict[str, dict[str, list[Any]]] = {}

            for item in items:
                snippet = item["snippet"]
                stats = item.get("statistics", {})
                views = int(stats.get("viewCount", 0))
                likes = int(stats.get("likeCount", 0))
                comments = int(stats.get("commentCount", 0))
                subs = subs_map.get(snippet["channelId"], 50000)
                days = _days_since(snippet["publishedAt"])
                thumbs = snippet.get("thumbnails", {})
                thumb_url = (
                    thumbs.get("medium", {}).get("url")
                    or thumbs.get("high", {}).get("url")
                    or ""
                )

                trending_videos.append(
                    {
                        "id": item["id"],
                        "title": snippet["title"],
                        "channelTitle": snippet["channelTitle"],
                        "channelSubscribers": subs,
                        "views": views,
                        "likes": likes,
                        "comments": comments,
                        "publishedAt": snippet["publishedAt"],
                        "thumbnail": thumb_url,
                        "outlierScore": round(views / max(subs, 1000), 2),
                        "viewsPerDay": round(views / days),
                        "url": f"https://www.youtube.com/watch?v={item['id']}",
                        "tags": snippet.get("tags", [])[:6],
                    }
                )

                cat_id = snippet.get("categoryId", "0")
                eng = ((likes + comments) / views * 100) if views > 0 else 0.0
                bucket = by_cat.setdefault(
                    cat_id, {"views": [], "engagements": [], "titles": []}
                )
                bucket["views"].append(views)
                bucket["engagements"].append(eng)
                bucket["titles"].append(snippet["title"])

            niches: list[dict[str, Any]] = []
            for cat_id, data in by_cat.items():
                name = cats_map.get(cat_id, f"Categoría {cat_id}")
                avg_views = round(sum(data["views"]) / len(data["views"]))
                eng_rate = round(
                    sum(data["engagements"]) / len(data["engagements"]), 2
                )
                top_kw = [k["word"] for k in _extract_top_keywords(data["titles"])[:5]]
                sample_count = len(data["views"])
                competition = (
                    "Alta" if sample_count >= 5 else "Media" if sample_count >= 3 else "Baja"
                )
                momentum = (
                    "Viral" if avg_views > 250000 else "Subiendo" if avg_views > 80000 else "Estable"
                )
                niches.append(
                    {
                        "id": f"cat-{cat_id}",
                        "name": name,
                        "query": " ".join(top_kw[:2]) if top_kw else name,
                        "avgViews": avg_views,
                        "engagementRate": eng_rate,
                        "competition": competition,
                        "momentum": momentum,
                        "topKeywords": top_kw,
                        "sampleCount": sample_count,
                    }
                )

            niches.sort(key=lambda n: n["avgViews"], reverse=True)
            trending_videos.sort(key=lambda v: v["outlierScore"], reverse=True)

            return {
                "mode": "live",
                "regionCode": region_code,
                "niches": niches or DEMO_NICHES,
                "trendingVideos": trending_videos,
            }
    except Exception as exc:
        return {
            "mode": "demo",
            "regionCode": region_code,
            "niches": DEMO_NICHES,
            "trendingVideos": _build_demo_videos("tendencias youtube"),
            "error": str(exc),
        }


async def search_youtube_niche_topics(
    query: str,
    region_code: str = "ES",
    order: str = "viewCount",
    api_key: str | None = None,
) -> dict[str, Any]:
    if not api_key:
        demo_videos = _build_demo_videos(query)
        return {
            "mode": "demo",
            "query": query,
            "videos": demo_videos,
            "topKeywords": _extract_top_keywords([v["title"] for v in demo_videos]),
        }

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            search_url = (
                "https://www.googleapis.com/youtube/v3/search"
                f"?part=snippet&type=video&q={quote(query)}"
                f"&regionCode={quote(region_code)}&order={quote(order)}"
                f"&maxResults=15&key={quote(api_key)}"
            )
            search_res = await client.get(search_url)
            if search_res.status_code != 200:
                demo_videos = _build_demo_videos(query)
                return {
                    "mode": "demo",
                    "query": query,
                    "videos": demo_videos,
                    "topKeywords": _extract_top_keywords(
                        [v["title"] for v in demo_videos]
                    ),
                    "error": f"YouTube API error ({search_res.status_code}): {search_res.text[:180]}",
                }

            search_items = search_res.json().get("items", [])
            video_ids = [
                i.get("id", {}).get("videoId")
                for i in search_items
                if i.get("id", {}).get("videoId")
            ]
            channel_ids = list(
                {
                    i.get("snippet", {}).get("channelId")
                    for i in search_items
                    if i.get("snippet", {}).get("channelId")
                }
            )

            if not video_ids:
                return {
                    "mode": "live",
                    "query": query,
                    "videos": [],
                    "topKeywords": [],
                }

            videos_url = (
                "https://www.googleapis.com/youtube/v3/videos"
                f"?part=snippet,statistics&id={','.join(video_ids)}&key={quote(api_key)}"
            )
            if channel_ids:
                channels_url = (
                    "https://www.googleapis.com/youtube/v3/channels"
                    f"?part=statistics&id={','.join(channel_ids)}&key={quote(api_key)}"
                )
                videos_res, channels_res = await asyncio.gather(
                    client.get(videos_url), client.get(channels_url)
                )
            else:
                videos_res = await client.get(videos_url)
                channels_res = None

            subs_map: dict[str, int] = {}
            if channels_res is not None and channels_res.status_code == 200:
                for ch in channels_res.json().get("items", []):
                    subs_map[ch["id"]] = int(
                        ch.get("statistics", {}).get("subscriberCount", 10000)
                    )

            videos: list[dict[str, Any]] = []
            for item in videos_res.json().get("items", []):
                snippet = item["snippet"]
                stats = item.get("statistics", {})
                views = int(stats.get("viewCount", 0))
                likes = int(stats.get("likeCount", 0))
                comments = int(stats.get("commentCount", 0))
                subs = subs_map.get(snippet["channelId"], 25000)
                days = _days_since(snippet["publishedAt"])
                thumbs = snippet.get("thumbnails", {})
                thumb_url = (
                    thumbs.get("medium", {}).get("url")
                    or thumbs.get("high", {}).get("url")
                    or ""
                )
                videos.append(
                    {
                        "id": item["id"],
                        "title": snippet["title"],
                        "channelTitle": snippet["channelTitle"],
                        "channelSubscribers": subs,
                        "views": views,
                        "likes": likes,
                        "comments": comments,
                        "publishedAt": snippet["publishedAt"],
                        "thumbnail": thumb_url,
                        "outlierScore": round(views / max(subs, 1000), 2),
                        "viewsPerDay": round(views / days),
                        "url": f"https://www.youtube.com/watch?v={item['id']}",
                        "tags": snippet.get("tags", [])[:6],
                    }
                )

            videos.sort(key=lambda v: v["outlierScore"], reverse=True)
            return {
                "mode": "live",
                "query": query,
                "videos": videos,
                "topKeywords": _extract_top_keywords([v["title"] for v in videos]),
            }
    except Exception as exc:
        demo_videos = _build_demo_videos(query)
        return {
            "mode": "demo",
            "query": query,
            "videos": demo_videos,
            "topKeywords": _extract_top_keywords([v["title"] for v in demo_videos]),
            "error": str(exc),
        }


async def verify_youtube_api_key(api_key: str) -> tuple[bool, int, str]:
    url = (
        "https://www.googleapis.com/youtube/v3/videoCategories"
        f"?part=snippet&regionCode=ES&key={quote(api_key)}"
    )
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        res = await client.get(url)
        if res.status_code == 200:
            return True, 200, "Conexión verificada con YouTube Data API v3."
        return False, res.status_code, f"Error {res.status_code}: {res.text[:140]}"


# ── Contexto de canal para el asistente conversacional ──────────────────

_YT_CHANNEL_ID_RE = re.compile(r"^UC[\w-]{22}$")
_YT_URL_RE = re.compile(r"youtube\.com/([\w./@%=-]+)", re.IGNORECASE)


def _parse_channel_identifier(raw: str) -> tuple[str, str]:
    """Clasifica un identificador de canal: 'id' | 'handle' | 'username' | 'custom'."""
    value = (raw or "").strip()
    if not value:
        return "empty", ""

    m = _YT_URL_RE.search(value)
    if m:
        parts = [p for p in m.group(1).split("/") if p]
        if parts:
            head = parts[0]
            if head.lower() == "channel" and len(parts) > 1:
                return "id", parts[1]
            if head.startswith("@"):
                return "handle", head.lstrip("@")
            if head.lower() == "user" and len(parts) > 1:
                return "username", parts[1]
            if head.lower() == "c" and len(parts) > 1:
                return "custom", parts[1]

    if value.startswith("@"):
        return "handle", value.lstrip("@")

    if _YT_CHANNEL_ID_RE.match(value):
        return "id", value

    # Nombre plano: se probará como handle y luego como usuario.
    return "handle", value


async def _resolve_channel(client: httpx.AsyncClient, kind: str, value: str, api_key: str) -> dict[str, Any] | None:
    """Resuelve un canal por varios criterios, con fallback a búsqueda."""
    attempts: list[tuple[str, str]] = []
    if kind == "id":
        attempts.append(("id", value))
    elif kind == "handle":
        attempts.extend([("forHandle", f"@{value}"), ("forHandle", value), ("forUsername", value)])
    elif kind == "username":
        attempts.extend([("forUsername", value), ("forHandle", f"@{value}")])
    elif kind == "custom":
        attempts.extend([("forHandle", f"@{value}"), ("forUsername", value)])

    for param, val in attempts:
        url = (
            "https://www.googleapis.com/youtube/v3/channels"
            f"?part=snippet,statistics,contentDetails&{param}={quote(val)}&key={quote(api_key)}"
        )
        res = await client.get(url)
        if res.status_code != 200:
            continue
        items = res.json().get("items", [])
        if items:
            return items[0]

    # Último recurso: búsqueda por nombre.
    search_url = (
        "https://www.googleapis.com/youtube/v3/search"
        f"?part=snippet&type=channel&q={quote(value)}&maxResults=1&key={quote(api_key)}"
    )
    res = await client.get(search_url)
    if res.status_code == 200:
        found = res.json().get("items", [])
        if found:
            channel_id = found[0].get("snippet", {}).get("channelId") or found[0].get("id", {}).get("channelId")
            if channel_id:
                url = (
                    "https://www.googleapis.com/youtube/v3/channels"
                    f"?part=snippet,statistics,contentDetails&id={channel_id}&key={quote(api_key)}"
                )
                detail = await client.get(url)
                if detail.status_code == 200:
                    items = detail.json().get("items", [])
                    if items:
                        return items[0]
    return None


def _optional_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _duration_seconds(value: str) -> int:
    match = re.fullmatch(
        r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value or "", re.IGNORECASE
    )
    if not match:
        return 0
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def _normalize_channel_video(item: dict[str, Any]) -> dict[str, Any]:
    snippet = item.get("snippet", {})
    stats = item.get("statistics", {})
    content = item.get("contentDetails", {})
    video_id = str(item.get("id") or "")
    tags = [str(tag).strip() for tag in snippet.get("tags", []) if str(tag).strip()]
    return {
        "id": video_id,
        "title": str(snippet.get("title") or "").strip(),
        "description": str(snippet.get("description") or "").strip(),
        "publishedAt": str(snippet.get("publishedAt") or ""),
        "duration": str(content.get("duration") or ""),
        "durationSeconds": _duration_seconds(str(content.get("duration") or "")),
        "tags": tags,
        "views": _optional_int(stats.get("viewCount")),
        "likes": _optional_int(stats.get("likeCount")),
        "comments": _optional_int(stats.get("commentCount")),
        "url": f"https://www.youtube.com/watch?v={video_id}",
    }


class _YouTubeRequestError(ValueError):
    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


def _youtube_auth(
    api_key: str | None = None, access_token: str | None = None
) -> tuple[str, dict[str, str]]:
    if access_token:
        return "", {"Authorization": f"Bearer {access_token}"}
    return f"&key={quote(api_key or '')}", {}


async def _fetch_all_public_video_metadata(
    client: httpx.AsyncClient,
    uploads: str,
    api_key: str | None = None,
    access_token: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Recorre todas las páginas y devuelve (metadatos públicos, IDs no disponibles)."""
    auth_query, headers = _youtube_auth(api_key, access_token)
    playlist_items: list[dict[str, Any]] = []
    page_token = ""
    seen_tokens: set[str] = set()
    while True:
        url = (
            "https://www.googleapis.com/youtube/v3/playlistItems"
            f"?part=snippet,contentDetails&playlistId={uploads}&maxResults=50"
            f"{auth_query}"
        )
        if page_token:
            url += f"&pageToken={quote(page_token)}"
        res = await client.get(url, headers=headers)
        if res.status_code != 200:
            raise _YouTubeRequestError(
                "No se pudo completar la lectura de los videos del canal "
                f"(playlistItems, HTTP {res.status_code}).",
                res.status_code,
            )
        payload = res.json()
        playlist_items.extend(payload.get("items", []))
        page_token = str(payload.get("nextPageToken") or "")
        if not page_token:
            break
        if page_token in seen_tokens:
            raise ValueError("YouTube devolvió una paginación repetida al leer el canal.")
        seen_tokens.add(page_token)

    video_ids = list(
        dict.fromkeys(
            video_id
            for item in playlist_items
            if (video_id := str(item.get("contentDetails", {}).get("videoId") or ""))
        )
    )
    records: list[dict[str, Any]] = []
    for start in range(0, len(video_ids), 50):
        batch = video_ids[start : start + 50]
        parts = (
            "snippet,statistics,contentDetails,status"
            if access_token
            else "snippet,statistics,contentDetails"
        )
        url = (
            "https://www.googleapis.com/youtube/v3/videos"
            f"?part={parts}&id={','.join(batch)}"
            f"&maxResults=50{auth_query}"
        )
        res = await client.get(url, headers=headers)
        if res.status_code != 200:
            raise _YouTubeRequestError(
                "No se pudieron obtener todos los metadatos de los videos "
                f"(videos, HTTP {res.status_code}).",
                res.status_code,
            )
        items = res.json().get("items", [])
        if access_token:
            items = [
                item
                for item in items
                if item.get("status", {}).get("privacyStatus") == "public"
            ]
        records.extend(_normalize_channel_video(item) for item in items)

    records.sort(key=lambda video: video["publishedAt"], reverse=True)
    found_ids = {video["id"] for video in records}
    unavailable = sum(1 for video_id in video_ids if video_id not in found_ids)
    return records, unavailable


def _select_analysis_videos(
    videos: list[dict[str, Any]], limit: int
) -> list[dict[str, Any]]:
    """Combina los videos más recientes y los de más vistas para un muestreo útil."""
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for video in videos[: limit // 2] + sorted(
        videos,
        key=lambda item: item["views"] if item["views"] is not None else -1,
        reverse=True,
    )[: limit - limit // 2]:
        if video["id"] not in seen:
            selected.append(video)
            seen.add(video["id"])
        if len(selected) >= limit:
            break
    for video in videos:
        if len(selected) >= limit:
            break
        if video["id"] not in seen:
            selected.append(video)
            seen.add(video["id"])
    return selected


async def _fetch_comment_sample(
    client: httpx.AsyncClient,
    videos: list[dict[str, Any]],
    api_key: str | None = None,
    access_token: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    selected = _select_analysis_videos(videos, COMMENT_VIDEO_SAMPLE_LIMIT)
    auth_query, headers = _youtube_auth(api_key, access_token)
    semaphore = asyncio.Semaphore(8)

    async def fetch_video(video: dict[str, Any]) -> dict[str, Any]:
        url = (
            "https://www.googleapis.com/youtube/v3/commentThreads"
            f"?part=snippet&videoId={quote(video['id'])}"
            f"&maxResults={COMMENT_SAMPLE_PER_VIDEO}&order=relevance&textFormat=plainText"
            f"{auth_query}"
        )
        try:
            async with semaphore:
                response = await client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            return {
                "videoId": video["id"],
                "videoTitle": video["title"],
                "comments": [],
                "errorCode": 0,
                "errorType": type(exc).__name__,
            }
        if response.status_code != 200:
            return {
                "videoId": video["id"],
                "videoTitle": video["title"],
                "comments": [],
                "errorCode": response.status_code,
                "errorType": "http",
            }

        comments = []
        for thread in response.json().get("items", []):
            snippet = (
                thread.get("snippet", {})
                .get("topLevelComment", {})
                .get("snippet", {})
            )
            text = html.unescape(str(snippet.get("textDisplay") or "").strip())
            text = re.sub(r"<[^>]*>", "", text)[:500]
            if text:
                comments.append(
                    {
                        "text": text,
                        "likeCount": _optional_int(snippet.get("likeCount")),
                        "publishedAt": str(snippet.get("publishedAt") or ""),
                    }
                )
        return {
            "videoId": video["id"],
            "videoTitle": video["title"],
            "comments": comments[:COMMENT_SAMPLE_PER_VIDEO],
        }

    records = await asyncio.gather(*(fetch_video(video) for video in selected))
    failures = [record for record in records if "errorCode" in record]
    comment_count = sum(len(record["comments"]) for record in records)
    coverage = {
        "videosRequested": len(selected),
        "videosWithComments": sum(bool(record["comments"]) for record in records),
        "commentsFetched": comment_count,
        "videosUnavailable": len(failures),
        "maxVideos": COMMENT_VIDEO_SAMPLE_LIMIT,
        "maxCommentsPerVideo": COMMENT_SAMPLE_PER_VIDEO,
        "errorCodes": sorted({record["errorCode"] for record in failures}),
        "errorTypes": sorted({record["errorType"] for record in failures}),
    }
    return records, coverage


def _parse_caption_text(value: str) -> str:
    lines: list[str] = []
    for raw_line in value.splitlines():
        line = raw_line.strip()
        if (
            not line
            or line.upper() == "WEBVTT"
            or "-->" in line
            or line.isdigit()
            or line.startswith(("NOTE", "STYLE", "REGION"))
        ):
            continue
        cleaned = html.unescape(re.sub(r"<[^>]*>", "", line)).strip()
        if cleaned and (not lines or lines[-1] != cleaned):
            lines.append(cleaned)
    return " ".join(lines)


async def _fetch_caption_sample(
    client: httpx.AsyncClient,
    videos: list[dict[str, Any]],
    access_token: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not access_token:
        return [], {
            "status": "oauth_required",
            "videosChecked": 0,
            "tracksDownloaded": 0,
            "videosWithoutTracks": 0,
            "videosUnavailable": 0,
            "quotaUnitsEstimated": 0,
        }

    selected = _select_analysis_videos(videos, CAPTION_VIDEO_SAMPLE_LIMIT)
    headers = {"Authorization": f"Bearer {access_token}"}
    semaphore = asyncio.Semaphore(4)
    download_attempts = 0

    async def fetch_video(video: dict[str, Any]) -> dict[str, Any]:
        nonlocal download_attempts
        list_url = (
            "https://www.googleapis.com/youtube/v3/captions"
            f"?part=id,snippet&videoId={quote(video['id'])}"
        )
        try:
            async with semaphore:
                listing = await client.get(list_url, headers=headers)
                if listing.status_code != 200:
                    return {
                        "videoId": video["id"],
                        "videoTitle": video["title"],
                        "errorCode": listing.status_code,
                        "errorType": "http",
                    }

                tracks = listing.json().get("items", [])
                tracks = [
                    track
                    for track in tracks
                    if track.get("snippet", {}).get("status") != "failed"
                ]
                if not tracks:
                    return {
                        "videoId": video["id"],
                        "videoTitle": video["title"],
                        "withoutTrack": True,
                    }

                track = next(
                    (
                        item
                        for item in tracks
                        if item.get("snippet", {}).get("trackKind") != "ASR"
                    ),
                    tracks[0],
                )
                download_attempts += 1
                download_url = (
                    "https://www.googleapis.com/youtube/v3/captions/"
                    f"{quote(str(track.get('id') or ''))}?tfmt=vtt"
                )
                downloaded = await client.get(download_url, headers=headers)
        except httpx.HTTPError as exc:
            return {
                "videoId": video["id"],
                "videoTitle": video["title"],
                "errorCode": 0,
                "errorType": type(exc).__name__,
            }
        if downloaded.status_code != 200:
            return {
                "videoId": video["id"],
                "videoTitle": video["title"],
                "errorCode": downloaded.status_code,
                "errorType": "http",
            }
        text = _parse_caption_text(downloaded.text)
        if not text:
            return {
                "videoId": video["id"],
                "videoTitle": video["title"],
                "withoutTrack": True,
            }
        return {
            "videoId": video["id"],
            "videoTitle": video["title"],
            "language": str(track.get("snippet", {}).get("language") or ""),
            "trackKind": str(track.get("snippet", {}).get("trackKind") or "standard"),
            "text": text[:30000],
            "truncated": len(text) > 30000,
        }

    records = await asyncio.gather(*(fetch_video(video) for video in selected))
    samples = [record for record in records if "text" in record]
    failures = [record for record in records if "errorCode" in record]
    without_tracks = sum(bool(record.get("withoutTrack")) for record in records)
    coverage = {
        "status": "partial" if failures else "sampled",
        "videosChecked": len(selected),
        "tracksDownloaded": len(samples),
        "videosWithoutTracks": without_tracks,
        "videosUnavailable": len(failures),
        "maxVideos": CAPTION_VIDEO_SAMPLE_LIMIT,
        "downloadAttempts": download_attempts,
        "quotaUnitsEstimated": len(selected) * 50 + download_attempts * 200,
        "errorCodes": sorted({record["errorCode"] for record in failures}),
        "errorTypes": sorted({record["errorType"] for record in failures}),
    }
    return samples, coverage


def _video_search_text(video: dict[str, Any]) -> str:
    return " ".join(
        [video["title"], video["description"], " ".join(video["tags"])]
    ).lower()


def _metadata_terms(videos: list[dict[str, Any]]) -> Counter[str]:
    counts: Counter[str] = Counter()
    for video in videos:
        cleaned = re.sub(r"[^\w\s]", " ", _video_search_text(video))
        terms = {
            word
            for word in cleaned.split()
            if len(word) >= 4 and not word.isdigit() and word not in STOP_WORDS
        }
        counts.update(terms)
    return counts


def _format_metric(value: int | None) -> str:
    return f"{value:,}".replace(",", ".") if value is not None else "no disponible"


def _build_complete_channel_about(
    channel: dict[str, Any],
    videos: list[dict[str, Any]],
    unavailable: int,
    comments_coverage: dict[str, Any],
    captions_coverage: dict[str, Any],
) -> str:
    """Resume todos los metadatos sin generar hechos mediante IA."""
    snippet = channel.get("snippet", {})
    stats = channel.get("statistics", {})
    total = len(videos)
    views = [video["views"] for video in videos if video["views"] is not None]
    likes = [video["likes"] for video in videos if video["likes"] is not None]
    comments = [video["comments"] for video in videos if video["comments"] is not None]
    durations = [video["durationSeconds"] for video in videos if video["durationSeconds"] > 0]
    dates = sorted(video["publishedAt"] for video in videos if video["publishedAt"])
    coverage = "COMPLETA" if unavailable == 0 else f"INCOMPLETA: {unavailable} IDs no disponibles"

    lines = [
        "COBERTURA Y LÍMITES DEL ANÁLISIS:",
        f"- Cobertura de metadatos públicos: {coverage}; {total} videos analizados.",
        "- Fuente: YouTube Data API v3. Se procesaron todos los registros obtenidos para los agregados y temas.",
        "- Incluye títulos, descripciones, etiquetas, fechas, duración, vistas, likes y estadísticas de comentarios cuando YouTube los expone.",
        "- Se muestrearon comentarios públicos: "
        f"{comments_coverage.get('commentsFetched', 0)} comentarios en "
        f"{comments_coverage.get('videosRequested', 0)} videos (máximo "
        f"{comments_coverage.get('maxCommentsPerVideo', COMMENT_SAMPLE_PER_VIDEO)} por video y "
        f"{comments_coverage.get('maxVideos', COMMENT_VIDEO_SAMPLE_LIMIT)} videos; "
        f"{comments_coverage.get('videosUnavailable', 0)} consultas fallidas).",
        "- Subtítulos descargados: "
        f"{captions_coverage.get('tracksDownloaded', 0)} de hasta "
        f"{captions_coverage.get('videosChecked', 0)} videos consultados; estimación de cuota: "
        f"{captions_coverage.get('quotaUnitsEstimated', 0)} unidades; "
        f"{captions_coverage.get('videosUnavailable', 0)} consultas fallidas.",
        "- No se analizan audio ni imágenes directamente. Los subtítulos no disponibles o videos fuera de la muestra no se consideran analizados.",
        f"- Descripciones disponibles: {sum(bool(video['description']) for video in videos)}/{total}. "
        f"Likes disponibles: {len(likes)}/{total}. Comentarios disponibles: {len(comments)}/{total}.",
        "",
        "DATOS DEL CANAL SEGÚN YOUTUBE:",
        f"- Nombre: {snippet.get('title', 'Canal')}",
        f"- Handle: {snippet.get('customUrl') or 'no disponible'}",
        f"- Descripción completa: {(snippet.get('description') or '').strip() or 'no disponible'}",
        f"- Suscriptores: {_format_metric(_optional_int(stats.get('subscriberCount')))}"
        + (" (ocultos por el canal)" if stats.get("hiddenSubscriberCount") else ""),
        f"- Visualizaciones acumuladas del canal: {_format_metric(_optional_int(stats.get('viewCount')))}",
        f"- Número de videos informado por YouTube: {_format_metric(_optional_int(stats.get('videoCount')))}",
        f"- País: {snippet.get('country') or 'no disponible'}",
        f"- Canal creado: {snippet.get('publishedAt') or 'no disponible'}",
        "",
        "AGREGADOS CALCULADOS SOBRE TODOS LOS VIDEOS OBTENIDOS:",
        f"- Suma de vistas de los videos con dato disponible: {_format_metric(sum(views))} ({len(views)}/{total} videos).",
        f"- Media de vistas: {_format_metric(round(sum(views) / len(views))) if views else 'no disponible'}; "
        f"mediana: {_format_metric(round(median(views))) if views else 'no disponible'}.",
        f"- Suma de likes expuestos: {_format_metric(sum(likes))}; suma de comentarios expuestos: {_format_metric(sum(comments))}.",
        f"- Duración mediana: {round(median(durations))} segundos; hasta 60 s: {sum(0 < video['durationSeconds'] <= 60 for video in videos)}; "
        f"más de 60 s: {sum(video['durationSeconds'] > 60 for video in videos)}."
        if durations
        else "- Duración no disponible.",
        f"- Rango de publicación: {dates[0] if dates else 'no disponible'} → {dates[-1] if dates else 'no disponible'}.",
    ]
    if views and len(likes) == total and len(comments) == total and sum(views) > 0:
        engagement = (sum(likes) + sum(comments)) / sum(views) * 100
        lines.append(f"- Engagement agregado (likes + comentarios / vistas): {engagement:.2f}%.")
    else:
        lines.append("- Engagement global no calculado: faltan likes, comentarios o vistas en algunos videos.")

    terms = _metadata_terms(videos)
    lines.extend(["", "TEMAS RECURRENTES EN TODOS LOS METADATOS (términos literales, no categorías inventadas):"])
    for term, count in terms.most_common(12):
        matching = [video for video in videos if term in _video_search_text(video)]
        known_views = [video["views"] for video in matching if video["views"] is not None]
        term_views = sum(known_views)
        examples = " | ".join(video["title"] for video in matching[:3])
        lines.append(
            f"- {term}: aparece en {count} videos; {_format_metric(term_views)} vistas conocidas "
            f"en {len(known_views)}/{count} de esos videos. Ejemplos: {examples}"
        )

    tag_counts: Counter[str] = Counter()
    for video in videos:
        tag_counts.update({tag.lower() for tag in video["tags"]})
    lines.append("- Etiquetas más repetidas: " + (", ".join(f"{tag} ({count})" for tag, count in tag_counts.most_common(15)) or "no disponibles"))

    by_views = sorted(videos, key=lambda video: video["views"] if video["views"] is not None else -1, reverse=True)
    by_velocity = sorted(
        videos,
        key=lambda video: (video["views"] or 0) / _days_since(video["publishedAt"]),
        reverse=True,
    )
    representatives: list[dict[str, Any]] = []
    seen: set[str] = set()
    for video in by_views[:8] + videos[:8] + by_velocity[:5]:
        if video["id"] not in seen:
            representatives.append(video)
            seen.add(video["id"])

    lines.extend(["", "EVIDENCIA DETALLADA DE VIDEOS DESTACADOS, RECIENTES Y DE MAYOR VELOCIDAD:"])
    for video in representatives:
        description = video["description"][:500] or "no disponible"
        lines.extend(
            [
                f"- {video['title']} | ID {video['id']} | {video['url']}",
                f"  Fecha: {video['publishedAt'] or 'no disponible'}; duración: {video['durationSeconds']} s; "
                f"vistas: {_format_metric(video['views'])}; likes: {_format_metric(video['likes'])}; "
                f"comentarios: {_format_metric(video['comments'])}; vistas/día: "
                f"{round((video['views'] or 0) / _days_since(video['publishedAt'])) if video['views'] is not None else 'no disponible'}.",
                f"  Etiquetas: {', '.join(video['tags'][:12]) or 'no disponibles'}. Descripción: {description}",
            ]
        )
    lines.extend(
        [
            "",
            "REGLA PARA LA IA: usa estos datos como única fuente factual sobre el canal. "
            "Si una conclusión no está respaldada aquí, preséntala como hipótesis o di que no hay datos suficientes.",
        ]
    )
    return "\n".join(lines)


async def _build_channel_context_response(
    client: httpx.AsyncClient,
    channel: dict[str, Any],
    api_key: str | None = None,
    access_token: str | None = None,
) -> dict[str, Any]:
    snippet = channel.get("snippet", {})
    stats = channel.get("statistics", {})
    uploads = (
        channel.get("contentDetails", {})
        .get("relatedPlaylists", {})
        .get("uploads", "")
    )

    videos: list[dict[str, Any]] = []
    unavailable = 0
    if uploads:
        videos, unavailable = await _fetch_all_public_video_metadata(
            client, uploads, api_key, access_token
        )

    audience_comments, comments_coverage = await _fetch_comment_sample(
        client, videos, api_key, access_token
    )
    video_captions, captions_coverage = await _fetch_caption_sample(
        client, videos, access_token
    )
    title = snippet.get("title", "Canal")
    description = (snippet.get("description") or "").strip()
    about = _build_complete_channel_about(
        channel, videos, unavailable, comments_coverage, captions_coverage
    )
    analysis_complete = unavailable == 0

    return {
        "channelId": channel.get("id", ""),
        "title": title,
        "handle": snippet.get("customUrl"),
        "description": description,
        "subscriberCount": _optional_int(stats.get("subscriberCount")),
        "videoCount": _optional_int(stats.get("videoCount")),
        "viewCount": _optional_int(stats.get("viewCount")),
        "publishedVideoTitles": [video["title"] for video in videos],
        "audienceComments": audience_comments,
        "commentsCoverage": comments_coverage,
        "videoCaptions": video_captions,
        "captionsCoverage": captions_coverage,
        "recentVideos": videos[:10],
        "videosAnalyzed": len(videos),
        "unavailableVideoCount": unavailable,
        "analysisComplete": analysis_complete,
        "analysisScope": "all-public-metadata",
        "includesTranscripts": bool(video_captions),
        "source": "YouTube Data API v3",
        "analyzedAt": datetime.now(timezone.utc).isoformat(),
        "about": about,
    }


def _oauth_access_error(status_code: int) -> dict[str, Any]:
    if status_code == 401:
        return {
            "error": "El token de acceso de Google no es válido o ha caducado. Vuelve a conectar YouTube.",
            "statusCode": 401,
        }
    if status_code == 403:
        return {
            "error": "YouTube rechazó los permisos del token. Concede el alcance https://www.googleapis.com/auth/youtube.force-ssl y vuelve a conectar YouTube.",
            "statusCode": 403,
        }
    return {
        "error": f"YouTube no pudo autorizar la lectura del canal propio (HTTP {status_code}). Revisa la conexión de Google.",
        "statusCode": 400,
    }


async def get_my_channel_context(
    access_token: str, channel_id: str | None = None
) -> dict[str, Any]:
    """Analiza únicamente los videos públicos de un canal autorizado por OAuth."""
    access_token = access_token.strip()
    channel_id = (channel_id or "").strip()
    if not access_token:
        return {"error": "El access token de Google es obligatorio.", "statusCode": 400}

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            url = (
                "https://www.googleapis.com/youtube/v3/channels"
                "?part=snippet,statistics,contentDetails&mine=true&maxResults=50"
            )
            res = await client.get(
                url, headers={"Authorization": f"Bearer {access_token}"}
            )
            if res.status_code != 200:
                return _oauth_access_error(res.status_code)

            channels = res.json().get("items", [])
            if not channels:
                return {
                    "error": "La cuenta de Google autorizada no tiene ningún canal de YouTube. Crea un canal o conecta otro canal manualmente.",
                    "statusCode": 400,
                }

            if channel_id:
                channel = next(
                    (item for item in channels if item.get("id") == channel_id), None
                )
                if not channel:
                    return {
                        "error": "El channelId indicado no pertenece a los canales autorizados. Selecciona uno de esos canales o conéctalo manualmente.",
                        "statusCode": 400,
                    }
            elif len(channels) > 1:
                return {
                    "error": "La cuenta tiene varios canales autorizados. Indica channelId para seleccionar uno o conecta el canal manualmente.",
                    "statusCode": 400,
                }
            else:
                channel = channels[0]

            return await _build_channel_context_response(
                client, channel, access_token=access_token
            )
    except _YouTubeRequestError as exc:
        if exc.status_code in (401, 403):
            return _oauth_access_error(exc.status_code)
        return {"error": f"Error analizando el canal: {exc}", "statusCode": 400}
    except Exception as exc:  # noqa: BLE001
        return {"error": f"Error analizando el canal: {exc}", "statusCode": 400}


async def get_channel_context(identifier: str, api_key: str | None = None) -> dict[str, Any]:
    """Analiza un canal (URL, @handle o ID) y devuelve contexto de contenido.

    El campo `about` resume los metadatos de todos los videos públicos obtenidos,
    con agregados y evidencia trazable para el asistente y los modelos de IA.
    """
    kind, value = _parse_channel_identifier(identifier)
    if kind == "empty":
        return {"error": "Indica la URL, el @handle o el ID del canal."}
    if not api_key:
        return {"error": "Configura tu YouTube Data API v3 Key en APIs para analizar tu canal."}

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            channel = await _resolve_channel(client, kind, value, api_key)
            if not channel:
                return {"error": f"No encontré el canal “{identifier}”. Revisa la URL o el handle."}
            return await _build_channel_context_response(client, channel, api_key)
    except Exception as exc:  # noqa: BLE001
        return {"error": f"Error analizando el canal: {exc}"}
