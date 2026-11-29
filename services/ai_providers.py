"""Servicio para analizar resultados de búsqueda con modelos de IA.

Dado un nicho/tema y los resultados reales obtenidos de YouTube, Reddit,
Hacker News y YouTube Suggest, un modelo de IA analiza esos datos y propone
sobre qué hablar (oportunidades de contenido), huecos detectados y palabras
clave emergentes.

Soporta proveedores compatibles con la API de OpenAI (OpenAI, DeepSeek, Groq),
Anthropic (Claude) y Google (Gemini). Todas las llamadas son asíncronas vía
httpx y esperan una respuesta JSON estructurada. El idioma de la respuesta lo
elige el usuario y se refuerza en el prompt.
"""

import json
import re
from typing import Any

import httpx

TIMEOUT_SECONDS = 90.0

# Modelos por defecto (noviembre 2026): serie GPT-6 de OpenAI, Claude 5.5 de
# Anthropic, Gemini 4 de Google, DeepSeek V4 y GPT-OSS/Llama en Groq.
# El frontend siempre envía un modelo válido de su catálogo (src/lib/aiModels.ts);
# estos defaults son el respaldo si llega un modelo vacío o desconocido.
DEFAULT_MODELS = {
    "openai": "gpt-6.2-sol",
    "anthropic": "claude-sonnet-5-5",
    "gemini": "gemini-4-hydrogen",
    "deepseek": "deepseek-flash",
    "groq": "openai/gpt-oss-120b",
}

LANG_NAMES = {
    "es": "español",
    "en": "inglés",
    "pt": "portugués",
    "fr": "francés",
    "de": "alemán",
    "it": "italiano",
    "ja": "japonés",
    "ko": "coreano",
}

# Proveedores compatibles con el esquema de chat/completions de OpenAI
OPENAI_COMPATIBLE = {
    "openai": {"url": "https://api.openai.com/v1/chat/completions", "label": "OpenAI"},
    "deepseek": {"url": "https://api.deepseek.com/chat/completions", "label": "DeepSeek"},
    "groq": {"url": "https://api.groq.com/openai/v1/chat/completions", "label": "Groq"},
}

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

SYSTEM_PROMPT = (
    "Eres un estratega de contenido experto en YouTube. Analizas datos reales de "
    "búsquedas (videos outliers, hilos de Reddit, historias de Hacker News y "
    "sugerencias de búsqueda) y propones oportunidades de video concretas y "
    "accionables. Respondes SIEMPRE en JSON válido, sin texto adicional ni "
    "bloques de código."
)


def _digest_results(results: dict[str, Any]) -> str:
    """Convierte los resultados reales en un texto compacto para el modelo."""
    lines: list[str] = []

    yt = results.get("youtube") or []
    if yt:
        lines.append("== VIDEOS OUTLIERS DE YOUTUBE (título | canal | vistas | outlier | vistas/día) ==")
        for v in yt:
            lines.append(
                f"- {v.get('title', '')} | {v.get('channel', '')} | "
                f"{v.get('views', 0)} | {v.get('outlierScore', 0)}x | {v.get('viewsPerDay', 0)}"
            )

    reddit = results.get("reddit") or []
    if reddit:
        lines.append("== HILOS DE REDDIT (subreddit | puntos | título) ==")
        for r in reddit:
            lines.append(f"- r/{r.get('subreddit', '')} | {r.get('score', 0)} pts | {r.get('title', '')}")

    hn = results.get("hackerNews") or []
    if hn:
        lines.append("== HACKER NEWS (puntos | título) ==")
        for h in hn:
            lines.append(f"- {h.get('points', 0)} pts | {h.get('title', '')}")

    suggestions = results.get("suggestions") or []
    if suggestions:
        lines.append("== SUGERENCIAS REALES DE BÚSQUEDA DE YOUTUBE ==")
        for s in suggestions:
            lines.append(f"- {s}")

    keywords = results.get("topKeywords") or []
    if keywords:
        words = ", ".join(f"{k.get('word', '')} ({k.get('count', 0)})" for k in keywords)
        lines.append(f"== PALABRAS CLAVE DOMINANTES EN LOS TÍTULOS == {words}")

    if not lines:
        lines.append("(sin resultados suficientes; basa el análisis en conocimiento general del tema)")
    return "\n".join(lines)


def build_analysis_prompt(query: str, region: str, lang: str, results: dict[str, Any]) -> str:
    lang_name = LANG_NAMES.get(lang.lower(), lang)
    return (
        f"Analiza los SIGUIENTES RESULTADOS REALES de una búsqueda de YouTube sobre "
        f"\"{query}\" (región {region}):\n\n{_digest_results(results)}\n\n"
        f"TAREA: di al creador SOBRE QUÉ PUEDE HABLAR basándote en esos datos.\n"
        f"- Identifica patrones: qué formatos/ángulos funcionan (outliers altos), qué pide la comunidad "
        f"(Reddit), qué es tendencia (HN) y qué está buscando la gente (sugerencias).\n"
        f"- Propón 8 oportunidades de video que encajen con esos patrones y cubran huecos no atendidos.\n"
        f"- Cada oportunidad debe citar 'evidence': el dato concreto de los resultados que la respalda.\n\n"
        f"IMPORTANTE: TODO el contenido de tu respuesta (summary, opportunities, gaps, keywords) "
        f"debe estar escrito EN {lang_name.upper()}. Los títulos en {lang_name}, como buscaría "
        f"un usuario de esa región.\n\n"
        "Devuelve exactamente este JSON:\n"
        '{"summary": "lectura general de los resultados en 2-3 frases", '
        '"opportunities": [{"title": "título de video", "angle": "enfoque", '
        '"demand": "Alta|Media|Baja", "keywords": ["kw1", "kw2"], '
        '"why": "por qué funciona ahora", "evidence": "dato real que lo respalda"}], '
        '"gaps": ["hueco detectado en los resultados"], '
        '"keywords": ["término emergente"]}'
    )


def _extract_json(text: str) -> dict[str, Any]:
    """Extrae el primer objeto JSON válido del texto del modelo."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise ValueError("El modelo no devolvió JSON válido.")


def _normalize_demand(value: Any) -> str:
    demand = str(value or "Media").strip().capitalize()
    return demand if demand in ("Alta", "Media", "Baja") else "Media"


def normalize_analysis(payload: dict[str, Any]) -> dict[str, Any]:
    opportunities_raw = payload.get("opportunities")
    if not isinstance(opportunities_raw, list):
        raise ValueError("El JSON del modelo no contiene la clave 'opportunities'.")

    opportunities: list[dict[str, Any]] = []
    for item in opportunities_raw:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        keywords_raw = item.get("keywords") or []
        keywords = (
            [str(k).strip() for k in keywords_raw if str(k).strip()][:5]
            if isinstance(keywords_raw, list)
            else []
        )
        opportunities.append(
            {
                "title": title,
                "angle": str(item.get("angle") or "").strip(),
                "demand": _normalize_demand(item.get("demand")),
                "keywords": keywords,
                "why": str(item.get("why") or "").strip(),
                "evidence": str(item.get("evidence") or "").strip(),
            }
        )

    if not opportunities:
        raise ValueError("El modelo no devolvió oportunidades utilizables.")

    gaps_raw = payload.get("gaps") or []
    keywords_raw = payload.get("keywords") or []
    return {
        "summary": str(payload.get("summary") or "").strip(),
        "opportunities": opportunities,
        "gaps": [str(g).strip() for g in gaps_raw if str(g).strip()][:6],
        "keywords": [str(k).strip() for k in keywords_raw if str(k).strip()][:10],
    }


def _raise_provider_error(label: str, status_code: int, body: str) -> None:
    if status_code in (401, 403):
        raise ValueError(f"Clave de {label} inválida o sin permisos (HTTP {status_code}).")
    if status_code == 429:
        raise ValueError(f"Límite de uso alcanzado en {label} (HTTP 429).")
    raise ValueError(f"Error de {label} (HTTP {status_code}): {body[:200]}")


async def _call_openai_compatible(
    provider: str, api_key: str, model: str, prompt: str
) -> str:
    cfg = OPENAI_COMPATIBLE[provider]
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.7,
        "max_tokens": 2500,
        "response_format": {"type": "json_object"},
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        res = await client.post(cfg["url"], json=body, headers=headers)
    if res.status_code >= 400:
        _raise_provider_error(cfg["label"], res.status_code, res.text)
    return res.json()["choices"][0]["message"]["content"]


async def _call_anthropic(api_key: str, model: str, prompt: str) -> str:
    body = {
        "model": model,
        "max_tokens": 2500,
        "system": SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": prompt}],
    }
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        res = await client.post(ANTHROPIC_URL, json=body, headers=headers)
    if res.status_code >= 400:
        _raise_provider_error("Anthropic", res.status_code, res.text)
    return res.json()["content"][0]["text"]


async def _call_gemini(api_key: str, model: str, prompt: str) -> str:
    body = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.7,
            "maxOutputTokens": 2500,
            "responseMimeType": "application/json",
        },
    }
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        res = await client.post(GEMINI_URL.format(model=model) + f"?key={api_key}", json=body)
    if res.status_code >= 400:
        _raise_provider_error("Gemini", res.status_code, res.text)
    return res.json()["candidates"][0]["content"]["parts"][0]["text"]


async def analyze_search_results(
    provider: str,
    api_key: str,
    model: str,
    query: str,
    region: str,
    lang: str,
    results: dict[str, Any],
) -> tuple[dict[str, Any], str]:
    """Analiza resultados reales y devuelve ({summary, opportunities, gaps, keywords}, modelo)."""
    used_model = (model or "").strip() or DEFAULT_MODELS.get(provider, "")
    prompt = build_analysis_prompt(query, region, lang, results)

    if provider in OPENAI_COMPATIBLE:
        content = await _call_openai_compatible(provider, api_key, used_model, prompt)
    elif provider == "anthropic":
        content = await _call_anthropic(api_key, used_model, prompt)
    elif provider == "gemini":
        content = await _call_gemini(api_key, used_model, prompt)
    else:
        raise ValueError(f"Proveedor de IA no soportado: {provider}")

    return normalize_analysis(_extract_json(content)), used_model
