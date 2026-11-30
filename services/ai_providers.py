"""Servicio para analizar resultados de búsqueda con modelos de IA.

Dado un nicho/tema y los resultados reales obtenidos de YouTube, Reddit,
Hacker News y YouTube Suggest, un modelo de IA analiza esos datos y propone
sobre qué hablar (oportunidades de contenido), huecos detectados y palabras
clave emergentes.

Soporta proveedores compatibles con la API de OpenAI (OpenAI, DeepSeek, Groq,
NVIDIA NIM), Anthropic (Claude) y Google (Gemini). Todas las llamadas son asíncronas vía
httpx y esperan una respuesta JSON estructurada. El idioma de la respuesta lo
elige el usuario y se refuerza en el prompt.
"""

import asyncio
import json
import random
import re
from typing import Any

import httpx

TIMEOUT_SECONDS = 90.0

# Modelos por defecto (noviembre 2026): serie GPT-6 de OpenAI, Claude 5.5 de
# Anthropic, Gemini 4 de Google, DeepSeek V4, GPT-OSS/Llama en Groq y Nemotron
# 3.5 en NVIDIA NIM.
# El frontend siempre envía un modelo válido de su catálogo (src/lib/aiModels.ts);
# estos defaults son el respaldo si llega un modelo vacío o desconocido.
DEFAULT_MODELS = {
    "openai": "gpt-6.2-sol",
    "anthropic": "claude-sonnet-5-5",
    "gemini": "gemini-4-hydrogen",
    "deepseek": "deepseek-flash",
    "groq": "openai/gpt-oss-120b",
    "nvidia": "nvidia/nemotron-3.5-bolt-e4b",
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
    "nvidia": {
        "url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "label": "NVIDIA NIM",
    },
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
        lines.append("(sin resultados suficientes; indica la falta de evidencia y no inventes métricas)")
    return "\n".join(lines)


def _format_channel_context(channel_context: dict[str, Any] | None) -> str:
    if not channel_context:
        return ""
    title = str(channel_context.get("title") or "").strip()
    about = str(channel_context.get("about") or "").strip()
    kind = str(channel_context.get("kind") or "").strip()
    if not title and not about:
        return ""
    header = "CANAL DEL CREADOR" if kind == "channel" else "DESCRIPCIÓN DEL CREADOR"
    parts = [f"== {header} =="]
    if title:
        parts.append(f"Nombre: {title}")
    if about:
        parts.append(f"Contexto / videos recientes: {about[:1200]}")
    return "\n".join(parts)


def build_analysis_prompt(
    query: str,
    region: str,
    lang: str,
    results: dict[str, Any],
    user_goal: str = "",
    channel_context: dict[str, Any] | None = None,
) -> str:
    lang_name = LANG_NAMES.get(lang.lower(), lang)
    context_block = _format_channel_context(channel_context)
    goal_block = f'PETICIÓN EXACTA DEL CREADOR: "{user_goal.strip()}"\n' if user_goal.strip() else ""
    channel_section = f"\n{context_block}\n" if context_block else ""
    alignment_instruction = (
        "- PRIORIZA Y ORDENA las oportunidades de mayor a menor según su ENCAJE CON EL CANAL "
        "(tono, temática y audiencia) y su POTENCIAL DE VISTAS (outlierScore alto, vistas/día, demanda real).\n"
        "- Indica en cada oportunidad 'channelFit' (\"Alta\", \"Media\" o \"Baja\") y explica en 'why' "
        "tanto por qué encaja con su canal como por qué tiene potencial de visitas.\n"
        if context_block or goal_block
        else "- Indica en 'why' por qué tiene alto potencial de vistas según los datos.\n"
    )
    return (
        f"Analiza los SIGUIENTES RESULTADOS REALES de una búsqueda de YouTube sobre "
        f"\"{query}\" (región {region}):\n"
        f"{goal_block}"
        f"{channel_section}\n"
        f"{_digest_results(results)}\n\n"
        f"TAREA: di al creador SOBRE QUÉ PUEDE HABLAR basándote en esos datos.\n"
        f"- Identifica patrones: qué formatos/ángulos funcionan (outliers altos), qué pide la comunidad "
        f"(Reddit), qué es tendencia (HN) y qué está buscando la gente (sugerencias).\n"
        f"{alignment_instruction}"
        f"- Propón hasta 8 oportunidades de video concretas que encajen con esos patrones y cubran huecos no atendidos.\n"
        f"- Cada oportunidad debe citar 'evidence': el dato concreto de los resultados que la respalda "
        f"(título, vistas, outlierScore, subreddit o sugerencia).\n"
        f"- No inventes vistas, métricas ni evidencia. Si los datos no respaldan una recomendación, "
        f"descártala antes que rellenar la lista.\n\n"
        f"IMPORTANTE: TODO el contenido de tu respuesta (summary, opportunities, gaps, keywords) "
        f"debe estar escrito EN {lang_name.upper()}. Los títulos en {lang_name}, como buscaría "
        f"un usuario de esa región.\n\n"
        "Devuelve exactamente este JSON:\n"
        '{"summary": "lectura general de los resultados y cómo se alinean con el canal en 2-3 frases", '
        '"opportunities": [{"title": "título de video", "angle": "enfoque", '
        '"demand": "Alta|Media|Baja", "channelFit": "Alta|Media|Baja", '
        '"keywords": ["kw1", "kw2"], '
        '"why": "por qué encaja con el canal y por qué tiene potencial de vistas", '
        '"evidence": "dato real que lo respalda"}], '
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
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                pass
        raise ValueError("El modelo no devolvió JSON válido.") from None


def _normalize_demand(value: Any) -> str:
    demand = str(value or "Media").strip().capitalize()
    return demand if demand in ("Alta", "Media", "Baja") else "Media"


def normalize_analysis(payload: dict[str, Any]) -> dict[str, Any]:
    """Valida y normaliza la respuesta del modelo de IA a análisis de búsqueda."""
    opportunities_raw = payload.get("opportunities")
    if not isinstance(opportunities_raw, list):
        raise ValueError("El JSON del modelo no contiene la clave 'opportunities'.")

    opportunities: list[dict[str, Any]] = []
    for idx, item in enumerate(opportunities_raw, start=1):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            raise ValueError(f"Oportunidad #{idx}: el título es obligatorio y no puede estar vacío.")
        if len(title) > 120:
            raise ValueError(f"Oportunidad #{idx}: el título excede los 120 caracteres ({len(title)}).")
        why = str(item.get("why") or "").strip()
        if not why:
            raise ValueError(f"Oportunidad #{idx}: la razón 'why' es obligatoria y no puede estar vacía.")
        if len(why) > 300:
            raise ValueError(f"Oportunidad #{idx}: 'why' excede los 300 caracteres ({len(why)}).")
        evidence = str(item.get("evidence") or "").strip()
        if not evidence:
            raise ValueError(f"Oportunidad #{idx}: la evidencia es obligatoria y no puede estar vacía.")
        if len(evidence) > 300:
            raise ValueError(f"Oportunidad #{idx}: la evidencia excede los 300 caracteres ({len(evidence)}).")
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
                "channelFit": _normalize_demand(item.get("channelFit")) if item.get("channelFit") else None,
                "keywords": keywords,
                "why": why,
                "evidence": evidence,
            }
        )

    if not opportunities:
        raise ValueError("El modelo no devolvió oportunidades utilizables.")

    if len(opportunities) > 8:
        raise ValueError(
            f"El modelo devolvió demasiadas oportunidades ({len(opportunities)}). "
            "El asistente muestra solo las 8 mejores."
        )

    # Verificación de resumen: debe tener sustancia
    summary = str(payload.get("summary") or "").strip()
    if len(summary) < 20:
        raise ValueError(
            "El resumen del modelo es demasiado corto para ser significativo. "
            "Inténtalo de nuevo con una petición más específica."
        )
    if len(summary) > 800:
        raise ValueError(
            "El resumen del modelo excede el límite de longitud permitido."
        )

    gaps_raw = payload.get("gaps") or []
    keywords_raw = payload.get("keywords") or []
    return {
        "summary": summary,
        "opportunities": opportunities,
        "gaps": [str(g).strip() for g in gaps_raw if str(g).strip()][:6],
        "keywords": [str(k).strip() for k in keywords_raw if str(k).strip()][:10],
    }


def _raise_provider_error(label: str, status_code: int, body: str) -> None:
    if status_code in (401, 403):
        raise ValueError(f"Clave de {label} inválida o sin permisos (HTTP {status_code}).")
    if status_code == 429:
        raise ValueError(f"Límite de uso alcanzado en {label} (HTTP 429).")
    if status_code == 503:
        raise ValueError(
            f"{label} no está disponible temporalmente (HTTP 503). "
            "Inténtalo de nuevo en unos segundos o elige otro modelo."
        )
    raise ValueError(f"Error de {label} (HTTP {status_code}): {body[:200]}")


async def _call_openai_compatible(
    provider: str,
    api_key: str,
    model: str,
    prompt: str,
    system_prompt: str = SYSTEM_PROMPT,
    max_tokens: int = 1500,
) -> str:
    cfg = OPENAI_COMPATIBLE[provider]
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.7,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    if provider == "nvidia":
        # El soporte de JSON mode varía entre modelos NIM; el prompt y
        # _extract_json ya garantizan y validan una respuesta JSON.
        body.pop("response_format")
        body["stream"] = False
        if model.startswith("nvidia/nemotron-"):
            body["chat_template_kwargs"] = {"enable_thinking": False}

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        res = await client.post(cfg["url"], json=body, headers=headers)
    if res.status_code >= 400:
        _raise_provider_error(cfg["label"], res.status_code, res.text)
    return res.json()["choices"][0]["message"]["content"]


async def _call_anthropic(
    api_key: str,
    model: str,
    prompt: str,
    system_prompt: str = SYSTEM_PROMPT,
    max_tokens: int = 1500,
) -> str:
    body = {
        "model": model,
        "max_tokens": max_tokens,
        "system": system_prompt,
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


async def _call_gemini(
    api_key: str,
    model: str,
    prompt: str,
    system_prompt: str = SYSTEM_PROMPT,
    thinking_level: str = "medium",
) -> str:
    # En Gemini 3/4, maxOutputTokens también descuenta los tokens de razonamiento.
    # Un límite pequeño puede agotarse antes de que el modelo escriba el JSON.
    body = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "thinkingConfig": {"thinkingLevel": thinking_level},
        },
    }
    url = GEMINI_URL.format(model=model) + f"?key={api_key}"
    res: httpx.Response | None = None

    # Las peticiones REST no reintentan automáticamente errores temporales.
    for attempt in range(3):
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
                res = await client.post(url, json=body)
        except httpx.TransportError as exc:
            if attempt == 2:
                raise ValueError(
                    "No se pudo conectar con Gemini. Revisa tu conexión e inténtalo de nuevo."
                ) from exc
        else:
            retryable = res.status_code == 408 or res.status_code == 429 or res.status_code >= 500
            if not retryable or attempt == 2:
                break
        await asyncio.sleep((2**attempt) + random.uniform(0, 0.25))

    if res is None:  # Protección de tipos; el bucle siempre devuelve respuesta o lanza error.
        raise ValueError("No se pudo obtener respuesta de Gemini.")
    if res.status_code >= 400:
        _raise_provider_error("Gemini", res.status_code, res.text)

    try:
        payload = res.json()
    except ValueError as exc:
        raise ValueError("Gemini devolvió una respuesta HTTP no válida.") from exc

    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        feedback = payload.get("promptFeedback") or {}
        reason = feedback.get("blockReason") if isinstance(feedback, dict) else None
        suffix = f" Motivo: {reason}." if reason else ""
        raise ValueError(f"Gemini no devolvió contenido.{suffix} Inténtalo de nuevo.")

    candidate = candidates[0]
    content_data = candidate.get("content") or {}
    parts = content_data.get("parts") or []
    content = "".join(
        part.get("text", "")
        for part in parts
        if isinstance(part, dict) and not part.get("thought") and isinstance(part.get("text"), str)
    ).strip()
    if not content:
        finish_reason = candidate.get("finishReason")
        if finish_reason == "MAX_TOKENS":
            raise ValueError("Gemini agotó sus tokens antes de generar el JSON. Inténtalo de nuevo.")
        suffix = f" (motivo: {finish_reason})" if finish_reason else ""
        raise ValueError(f"Gemini devolvió una respuesta vacía{suffix}. Inténtalo de nuevo.")
    return content


async def _call_provider(
    provider: str,
    api_key: str,
    model: str,
    prompt: str,
    system_prompt: str = SYSTEM_PROMPT,
    max_tokens: int = 1500,
    thinking_level: str = "medium",
) -> tuple[str, str]:
    used_model = (model or "").strip() or DEFAULT_MODELS.get(provider, "")
    if provider in OPENAI_COMPATIBLE:
        content = await _call_openai_compatible(
            provider, api_key, used_model, prompt, system_prompt, max_tokens
        )
    elif provider == "anthropic":
        content = await _call_anthropic(
            api_key, used_model, prompt, system_prompt, max_tokens
        )
    elif provider == "gemini":
        content = await _call_gemini(
            api_key, used_model, prompt, system_prompt, thinking_level
        )
    else:
        raise ValueError(f"Proveedor de IA no soportado: {provider}")
    return content, used_model


async def analyze_search_results(
    provider: str,
    api_key: str,
    model: str,
    query: str,
    region: str,
    lang: str,
    results: dict[str, Any],
    user_goal: str = "",
    channel_context: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str]:
    """Analiza resultados reales y devuelve ({summary, opportunities, gaps, keywords}, modelo)."""
    prompt = build_analysis_prompt(query, region, lang, results, user_goal, channel_context)
    content, used_model = await _call_provider(provider, api_key, model, prompt)
    return normalize_analysis(_extract_json(content)), used_model


INTENT_SYSTEM_PROMPT = (
    "Eres un asistente experto en búsqueda de YouTube. Tu trabajo es entender la intención "
    "conversacional de un creador de contenido y traducirla en 2 o 3 consultas de búsqueda "
    "cortas, naturales y efectivas para la API de YouTube (como buscaría la gente en YouTube). "
    "Respondes SIEMPRE en JSON válido, sin texto adicional ni bloques de código."
)


async def analyze_user_intent(
    provider: str,
    api_key: str,
    model: str,
    message: str,
    region: str,
    lang: str,
    channel_context: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str]:
    """Interpreta lo que pide el usuario y genera búsquedas cortas óptimas para YouTube."""
    lang_name = LANG_NAMES.get(lang.lower(), lang)
    context_block = _format_channel_context(channel_context)
    channel_section = f"\n{context_block}\n" if context_block else ""
    prompt = (
        f'MENSAJE DEL CREADOR: "{message.strip()}"\n'
        f"REGIÓN: {region} | IDIOMA: {lang_name}\n"
        f"{channel_section}\n"
        "TAREA:\n"
        "1. Resume en 1 frase corta lo que el creador quiere investigar.\n"
        "2. Genera exactamente 3 consultas de búsqueda cortas (de 2 a 5 palabras cada una, "
        f"en {lang_name}, sin signos de puntuación ni palabras de relleno como 'quiero hablar de') "
        "que tengan alta probabilidad de devolver videos populares reales en YouTube sobre ese tema"
        f"{' y alineados con su canal' if context_block else ''}.\n"
        "   Ordénalas de la más precisa/prometedora a alternativas más amplias.\n\n"
        "Devuelve exactamente este JSON:\n"
        '{"intentSummary": "resumen corto en 1 frase", '
        '"searchQueries": ["consulta corta 1", "consulta corta 2", "consulta corta 3"]}'
    )
    content, used_model = await _call_provider(
        provider,
        api_key,
        model,
        prompt,
        system_prompt=INTENT_SYSTEM_PROMPT,
        max_tokens=450,
        thinking_level="low",
    )
    parsed = _extract_json(content)
    queries_raw = parsed.get("searchQueries") or []
    queries = [
        str(q).strip()
        for q in queries_raw
        if isinstance(q, (str, int, float)) and str(q).strip()
    ][:3]
    if not queries:
        raise ValueError("El modelo no devolvió consultas de búsqueda válidas.")
    if len(queries) < 3:
        raise ValueError(
            f"Se esperavam 3 consultas de búsqueda, se generaron {len(queries)}. "
            "Inténtalo de nuevo o reescribe tu petición."
        )
    # Verificación de longitud: cada consulta debe tener entre 2 y 5 palabras.
    word_counts = [len(str(q).split()) for q in queries]
    short_or_long = [q for q, wc in zip(queries, word_counts) if not (2 <= wc <= 5)]
    if short_or_long:
        raise ValueError(
            f"Algunas consultas tienen un número de palabras fuera del rango 2-5: {short_or_long}. "
            "Reescribe las consultas para que sean cortas y efectivas."
        )
    return {
        "intentSummary": str(parsed.get("intentSummary") or "").strip(),
        "searchQueries": queries,
    }, used_model
