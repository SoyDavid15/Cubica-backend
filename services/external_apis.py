from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import httpx

USER_AGENT = "MonoYouTubeStudio/1.0 (creator-research-tool)"
TIMEOUT = 10.0


async def fetch_youtube_suggestions(query: str, lang: str = "es") -> list[str]:
    url = (
        "https://suggestqueries.google.com/complete/search"
        f"?client=firefox&ds=yt&hl={quote(lang)}&q={quote(query)}"
    )
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            res = await client.get(url, headers={"User-Agent": USER_AGENT})
            if res.status_code != 200:
                return []
            data = res.json()
            if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list):
                return [str(item) for item in data[1][:12]]
            return []
    except Exception:
        return []


async def fetch_reddit_topics(query: str) -> list[dict[str, Any]]:
    url = f"https://www.reddit.com/search.json?q={quote(query)}&sort=hot&t=week&limit=10"
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            res = await client.get(url, headers={"User-Agent": USER_AGENT})
            if res.status_code != 200:
                return []
            payload = res.json()
            children = payload.get("data", {}).get("children", [])
            results: list[dict[str, Any]] = []
            for item in children:
                d = item.get("data", {})
                results.append(
                    {
                        "id": d.get("id", ""),
                        "title": d.get("title", ""),
                        "subreddit": d.get("subreddit", ""),
                        "score": d.get("score", 0) or 0,
                        "comments": d.get("num_comments", 0) or 0,
                        "url": f"https://www.reddit.com{d.get('permalink', '')}",
                        "createdUtc": d.get("created_utc", 0),
                    }
                )
            return results
    except Exception:
        return []


async def fetch_hacker_news_topics(query: str) -> list[dict[str, Any]]:
    url = f"https://hn.algolia.com/api/v1/search?query={quote(query)}&tags=story&hitsPerPage=8"
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            res = await client.get(url)
            if res.status_code != 200:
                return []
            payload = res.json()
            hits = payload.get("hits", [])
            results: list[dict[str, Any]] = []
            for h in hits:
                title = h.get("title")
                if not title:
                    continue
                obj_id = h.get("objectID", "")
                results.append(
                    {
                        "id": obj_id,
                        "title": title,
                        "points": h.get("points", 0) or 0,
                        "comments": h.get("num_comments", 0) or 0,
                        "url": h.get("url")
                        or f"https://news.ycombinator.com/item?id={obj_id}",
                        "createdAt": h.get("created_at", ""),
                    }
                )
            return results
    except Exception:
        return []


async def fetch_wikipedia_trending(lang: str = "es") -> list[dict[str, Any]]:
    target_date = datetime.now(timezone.utc) - timedelta(days=2)
    yyyy = target_date.strftime("%Y")
    mm = target_date.strftime("%m")
    dd = target_date.strftime("%d")
    url = (
        f"https://wikimedia.org/api/rest_v1/metrics/pageviews/top/"
        f"{quote(lang)}.wikipedia/all-access/{yyyy}/{mm}/{dd}"
    )
    ignored_prefixes = (
        "Especial:",
        "Special:",
        "Wikipedia:",
        "Archivo:",
        "File:",
        "Main_Page",
        "Wikipedia:Portada",
    )
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            res = await client.get(url, headers={"User-Agent": USER_AGENT})
            if res.status_code != 200:
                return []
            payload = res.json()
            items = payload.get("items", [])
            articles = items[0].get("articles", []) if items else []
            results: list[dict[str, Any]] = []
            for a in articles:
                name = a.get("article", "")
                if name == "-" or any(name.startswith(p) for p in ignored_prefixes):
                    continue
                results.append(
                    {
                        "article": name.replace("_", " "),
                        "views": a.get("views", 0),
                        "rank": a.get("rank", 0),
                    }
                )
                if len(results) >= 12:
                    break
            return results
    except Exception:
        return []
