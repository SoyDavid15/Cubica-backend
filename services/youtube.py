import asyncio
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import httpx

TIMEOUT = 12.0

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
