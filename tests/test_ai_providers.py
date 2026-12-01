import unittest
from unittest.mock import AsyncMock, patch

import httpx

from services import ai_providers


class FakeAsyncClient:
    responses = []
    calls = []

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return None

    async def post(self, url, json, headers=None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def response(status_code, payload):
    return httpx.Response(status_code=status_code, json=payload)


def gemini_payload(text='{"intentSummary":"Buscar ideas","searchQueries":["ideas"]}'):
    return {
        "candidates": [
            {
                "content": {"parts": [{"text": text}]},
                "finishReason": "STOP",
            }
        ]
    }


class AnalysisPromptTests(unittest.TestCase):
    def test_demo_youtube_results_are_explicitly_unusable_as_evidence(self):
        prompt = ai_providers.build_analysis_prompt(
            "automatización",
            "ES",
            "es",
            {
                "youtubeMode": "demo",
                "youtubeQuery": "automatización",
                "youtube": [{"title": "Video de ejemplo", "views": 123}],
            },
            channel_context={
                "kind": "channel",
                "title": "Mi canal",
                "about": "TEMAS RECURRENTES: automatización",
            },
        )

        self.assertIn("Estado: demo", prompt)
        self.assertIn("no generes oportunidades", prompt)
        self.assertIn("contexto del canal como referencia RAG", prompt)
        self.assertIn("hipótesis, no como una predicción", prompt)

    def test_analysis_prompt_includes_all_published_titles_as_exclusions(self):
        prompt = ai_providers.build_analysis_prompt(
            "cocina",
            "ES",
            "es",
            {"youtubeMode": "live", "youtube": [{"title": "Pan artesanal", "views": 1000}]},
            channel_context={
                "kind": "channel",
                "title": "Mi canal",
                "about": "Videos de cocina",
                "publishedVideoTitles": ["Pan artesanal", "Cómo hacer pizza"],
            },
        )

        self.assertIn("TÍTULOS RELEVANTES DE 2 VIDEOS PÚBLICOS ANALIZADOS", prompt)
        self.assertIn("- Pan artesanal", prompt)
        self.assertIn("- Cómo hacer pizza", prompt)
        self.assertIn("No propongas el mismo video", prompt)

    def test_analysis_prompt_uses_relevant_comments_and_captions_as_limited_evidence(self):
        prompt = ai_providers.build_analysis_prompt(
            "cocina",
            "ES",
            "es",
            {"youtubeMode": "live", "youtube": [{"title": "Cocina", "views": 1000}]},
            channel_context={
                "kind": "channel",
                "title": "Mi canal",
                "about": "Videos de cocina",
                "audienceComments": [
                    {
                        "videoTitle": "Pan en casa",
                        "comments": [{"text": "¿Cómo se hace masa madre?", "likeCount": 4}],
                    }
                ],
                "commentsCoverage": {
                    "commentsFetched": 1,
                    "videosRequested": 1,
                    "maxCommentsPerVideo": 20,
                },
                "videoCaptions": [
                    {
                        "videoTitle": "Masa madre desde cero",
                        "language": "es",
                        "trackKind": "standard",
                        "text": "Explico cómo alimentar la masa madre.",
                    }
                ],
                "captionsCoverage": {"tracksDownloaded": 1, "videosChecked": 1},
            },
        )

        self.assertIn("¿Cómo se hace masa madre?", prompt)
        self.assertIn("Explico cómo alimentar la masa madre.", prompt)
        self.assertIn("no representa todos los comentarios", prompt)
        self.assertIn("muestra limitada por disponibilidad y cuota", prompt)

    def test_analysis_can_return_no_opportunities_when_evidence_is_insufficient(self):
        result = ai_providers.normalize_analysis(
            {
                "summary": "No hay datos verificables suficientes para recomendar una idea.",
                "opportunities": [],
                "gaps": ["Faltan resultados reales de YouTube"],
                "keywords": [],
            }
        )

        self.assertEqual(result["opportunities"], [])

    def test_analysis_filters_repeated_topics_against_published_titles(self):
        result = ai_providers.normalize_analysis(
            {
                "summary": "Se evaluaron las ideas y las señales disponibles para el canal.",
                "opportunities": [
                    {
                        "title": "Pan artesanal paso a paso",
                        "why": "Coincide con las señales observadas.",
                        "evidence": "Título: Pan fermentado; 1000 vistas",
                    },
                    {
                        "title": "Cómo cultivar tomates en casa",
                        "why": "Tema distinto al contenido previo.",
                        "evidence": "Título: Huerto urbano; 900 vistas",
                    },
                ],
                "gaps": [],
                "keywords": [],
            },
            ["Cómo hacer pan artesanal paso a paso"],
        )

        self.assertEqual(result["duplicatesSkipped"], 1)
        self.assertEqual(
            [item["title"] for item in result["opportunities"]],
            ["Cómo cultivar tomates en casa"],
        )

    def test_analysis_filters_same_game_or_franchise_with_new_wording(self):
        result = ai_providers.normalize_analysis(
            {
                "summary": "Se compararon los temas propuestos con el historial publicado del canal.",
                "opportunities": [
                    {
                        "title": "¿Por qué los shooters militares ya no sorprenden?",
                        "angle": "Un análisis actual de CoD",
                        "keywords": ["Call of Duty"],
                        "why": "Los videos recientes sugieren interés.",
                        "evidence": "Título: Shooter destacado; 1000 vistas",
                    },
                    {
                        "title": "¿Qué pasó con la simulación de vida?",
                        "angle": "El futuro de Los Sims",
                        "keywords": ["Los Sims"],
                        "why": "La audiencia busca nuevas opciones.",
                        "evidence": "Título: Simuladores populares; 900 vistas",
                    },
                    {
                        "title": "El juego indie de terror que sorprendió a todos",
                        "angle": "Cómo triunfan los estudios pequeños",
                        "keywords": ["juegos indie", "terror"],
                        "why": "Un tema distinto a las franquicias ya cubiertas.",
                        "evidence": "Título: Indie de terror; 800 vistas",
                    },
                ],
                "gaps": [],
                "keywords": [],
            },
            [
                "¿Por qué Call of Duty perdió su esencia?",
                "Los Sims está muriendo y nadie lo dice",
            ],
        )

        self.assertEqual(result["duplicatesSkipped"], 2)
        self.assertEqual(
            [item["title"] for item in result["opportunities"]],
            ["El juego indie de terror que sorprendió a todos"],
        )


class GeminiProviderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        FakeAsyncClient.responses = []
        FakeAsyncClient.calls = []
        self.client_patch = patch.object(ai_providers.httpx, "AsyncClient", FakeAsyncClient)
        self.client_patch.start()
        self.sleep = AsyncMock()
        self.sleep_patch = patch.object(ai_providers.asyncio, "sleep", self.sleep)
        self.sleep_patch.start()

    def tearDown(self):
        self.sleep_patch.stop()
        self.client_patch.stop()

    async def test_gemini_uses_thinking_level_without_small_output_cap(self):
        FakeAsyncClient.responses = [response(200, gemini_payload())]

        content = await ai_providers._call_gemini(
            "test-key", "gemini-4-hydrogen", "test", thinking_level="low"
        )

        self.assertIn('"searchQueries"', content)
        config = FakeAsyncClient.calls[0]["json"]["generationConfig"]
        self.assertEqual(config["thinkingConfig"], {"thinkingLevel": "low"})
        self.assertNotIn("maxOutputTokens", config)
        self.assertNotIn("temperature", config)

    async def test_gemini_ignores_thought_parts(self):
        payload = gemini_payload()
        payload["candidates"][0]["content"]["parts"] = [
            {"thought": True, "text": "Razonamiento interno"},
            {"text": '{"intentSummary":"Ideas","searchQueries":["videos"]}'},
        ]
        FakeAsyncClient.responses = [response(200, payload)]

        content = await ai_providers._call_gemini("test-key", "gemini-4-hydrogen", "test")

        self.assertEqual(content, '{"intentSummary":"Ideas","searchQueries":["videos"]}')

    async def test_gemini_retries_temporary_unavailable_errors(self):
        unavailable = {"error": {"code": 503, "status": "UNAVAILABLE"}}
        FakeAsyncClient.responses = [
            response(503, unavailable),
            response(503, unavailable),
            response(200, gemini_payload()),
        ]

        content = await ai_providers._call_gemini("test-key", "gemini-4-hydrogen", "test")

        self.assertIn('"searchQueries"', content)
        self.assertEqual(len(FakeAsyncClient.calls), 3)
        self.assertEqual(self.sleep.await_count, 2)

    async def test_gemini_returns_clear_error_after_retries(self):
        unavailable = {"error": {"code": 503, "status": "UNAVAILABLE"}}
        FakeAsyncClient.responses = [response(503, unavailable) for _ in range(3)]

        with self.assertRaisesRegex(ValueError, "no está disponible temporalmente"):
            await ai_providers._call_gemini("test-key", "gemini-4-hydrogen", "test")

        self.assertEqual(len(FakeAsyncClient.calls), 3)

    async def test_gemini_reports_empty_truncated_response(self):
        FakeAsyncClient.responses = [
            response(
                200,
                {"candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}]},
            )
        ]

        with self.assertRaisesRegex(ValueError, "agotó sus tokens"):
            await ai_providers._call_gemini("test-key", "gemini-4-hydrogen", "test")


class UserIntentTests(unittest.IsolatedAsyncioTestCase):
    async def test_general_question_returns_direct_answer_without_search(self):
        provider_call = AsyncMock(
            return_value=(
                '{"mode":"conversation","response":"La retención mide cuánto tiempo ven tu video.",'
                '"intentSummary":"","searchQueries":[]}',
                "gemini-4-hydrogen",
            )
        )
        with patch.object(ai_providers, "_call_provider", provider_call):
            intent, _ = await ai_providers.analyze_user_intent(
                "gemini",
                "test-key",
                "gemini-4-hydrogen",
                "¿Qué es la retención?",
                "ES",
                "es",
                {"kind": "channel", "title": "Mi canal", "about": "Videos de tecnología"},
                [{"role": "user", "content": "Hablemos de YouTube"}],
            )

        self.assertEqual(intent["mode"], "conversation")
        self.assertIn("retención", intent["response"])
        self.assertEqual(intent["searchQueries"], [])
        prompt = provider_call.await_args.args[3]
        self.assertNotIn("HISTORIAL RECIENTE", prompt)
        self.assertNotIn("Hablemos de YouTube", prompt)
        self.assertNotIn("Mi canal", prompt)
        self.assertEqual(provider_call.await_args.kwargs["max_tokens"], 1600)

    async def test_greeting_is_answered_without_ai_or_channel_context(self):
        provider_call = AsyncMock()

        with patch.object(ai_providers, "_call_provider", provider_call):
            intent, model = await ai_providers.analyze_user_intent(
                "nvidia",
                "test-key",
                "nemotron",
                "Hola",
                "ES",
                "es",
                {
                    "kind": "channel",
                    "title": "Mi canal",
                    "about": "Billie Bust Up",
                },
            )

        self.assertEqual(intent["mode"], "conversation")
        self.assertEqual(intent["response"], "¡Hola! ¿En qué puedo ayudarte?")
        self.assertEqual(model, "nemotron")
        provider_call.assert_not_awaited()

    async def test_channel_question_still_receives_channel_context(self):
        provider_call = AsyncMock(
            return_value=(
                '{"mode":"conversation","response":"Tus videos recientes...",'
                '"intentSummary":"","searchQueries":[]}',
                "nemotron",
            )
        )

        with patch.object(ai_providers, "_call_provider", provider_call):
            await ai_providers.analyze_user_intent(
                "nvidia",
                "test-key",
                "nemotron",
                "¿Qué videos de mi canal tienen más vistas?",
                "ES",
                "es",
                {"kind": "channel", "title": "Mi canal", "about": "Datos del canal"},
            )

        self.assertIn("Mi canal", provider_call.await_args.args[3])

    async def test_explicit_follow_up_uses_history_but_repetition_complaint_does_not(self):
        response_json = (
            '{"mode":"conversation","response":"Aquí está la aclaración.",'
            '"intentSummary":"","searchQueries":[]}'
        )
        history = [{"role": "assistant", "content": "Respuesta anterior sobre videojuegos."}]

        with patch.object(
            ai_providers,
            "_call_provider",
            AsyncMock(return_value=(response_json, "gemini-4-hydrogen")),
        ) as provider_call:
            await ai_providers.analyze_user_intent(
                "gemini", "test-key", "gemini-4-hydrogen",
                "¿Y cuál de esos tiene más vistas?", "ES", "es",
                history=history,
            )
            follow_up_prompt = provider_call.await_args.args[3]
            self.assertIn("Respuesta anterior sobre videojuegos", follow_up_prompt)

            await ai_providers.analyze_user_intent(
                "gemini", "test-key", "gemini-4-hydrogen",
                "Sigue dándome el mismo resultado", "ES", "es",
                history=history,
            )
            complaint_prompt = provider_call.await_args.args[3]
            self.assertNotIn("HISTORIAL RECIENTE", complaint_prompt)
            self.assertNotIn("Respuesta anterior sobre videojuegos", complaint_prompt)

    async def test_video_opportunities_keep_research_flow(self):
        provider_call = AsyncMock(
            return_value=(
                '{"mode":"research","response":"","intentSummary":"Buscar oportunidades de IA",'
                '"searchQueries":["ia para principiantes","automatización con ia","crear contenido ia"]}',
                "gemini-4-hydrogen",
            )
        )
        with patch.object(ai_providers, "_call_provider", provider_call):
            intent, _ = await ai_providers.analyze_user_intent(
                "gemini",
                "test-key",
                "gemini-4-hydrogen",
                "Sugiéreme oportunidades de video sobre IA",
                "ES",
                "es",
            )

        self.assertEqual(intent["mode"], "research")
        self.assertEqual(intent["response"], "")
        self.assertEqual(len(intent["searchQueries"]), 3)

    async def test_forced_suggestions_reject_a_conversational_model_answer(self):
        provider_call = AsyncMock(
            return_value=(
                '{"mode":"conversation","response":"No tengo datos sobre Billie Bust Up.",'
                '"intentSummary":"","searchQueries":[]}',
                "nemotron",
            )
        )

        with patch.object(ai_providers, "_call_provider", provider_call):
            with self.assertRaisesRegex(ValueError, "consultas de búsqueda válidas"):
                await ai_providers.analyze_user_intent(
                    "nvidia",
                    "test-key",
                    "nemotron",
                    "Dame ideas para mi próximo video",
                    "ES",
                    "es",
                    {"kind": "channel", "title": "Mi canal", "about": "Videojuegos"},
                )

        request = provider_call.await_args
        self.assertIn("OBLIGATORIAMENTE devuelve mode research", request.args[3])
        self.assertIn("no incluyas una respuesta conversacional", request.args[3])
        self.assertNotIn('"mode": "conversation"', request.args[3])
        self.assertEqual(
            request.kwargs["response_schema"]["properties"]["mode"]["enum"],
            ["research"],
        )


class NvidiaProviderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        FakeAsyncClient.responses = []
        FakeAsyncClient.calls = []
        self.client_patch = patch.object(ai_providers.httpx, "AsyncClient", FakeAsyncClient)
        self.client_patch.start()

    def tearDown(self):
        self.client_patch.stop()

    async def test_bolt_uses_strict_json_schema_without_reasoning(self):
        FakeAsyncClient.responses = [
            response(
                200,
                {
                    "choices": [
                        {
                            "message": {"content": '{"mode":"conversation"}'},
                            "finish_reason": "stop",
                        }
                    ]
                },
            )
        ]

        content = await ai_providers._call_openai_compatible(
            "nvidia",
            "test-key",
            "nvidia/nemotron-3.5-bolt-e4b",
            "test",
            response_schema=ai_providers.INTENT_JSON_SCHEMA,
        )

        self.assertEqual(content, '{"mode":"conversation"}')
        body = FakeAsyncClient.calls[0]["json"]
        self.assertEqual(body["response_format"]["type"], "json_schema")
        self.assertTrue(body["response_format"]["json_schema"]["strict"])
        self.assertEqual(body["response_format"]["json_schema"]["schema"], ai_providers.INTENT_JSON_SCHEMA)
        self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False})
        self.assertFalse(body["stream"])

    async def test_other_nvidia_models_keep_prompt_json_compatibility(self):
        FakeAsyncClient.responses = [
            response(
                200,
                {"choices": [{"message": {"content": '{"ok":true}'}, "finish_reason": "stop"}]},
            )
        ]

        await ai_providers._call_openai_compatible(
            "nvidia", "test-key", "meta/llama-3.3-70b-instruct", "test"
        )

        self.assertNotIn("response_format", FakeAsyncClient.calls[0]["json"])

    async def test_nvidia_reports_json_truncated_by_token_limit(self):
        FakeAsyncClient.responses = [
            response(
                200,
                {"choices": [{"message": {"content": '{"mode":'}, "finish_reason": "length"}]},
            )
        ]

        with self.assertRaisesRegex(ValueError, "cortó el JSON"):
            await ai_providers._call_openai_compatible(
                "nvidia", "test-key", "nvidia/nemotron-3.5-bolt-e4b", "test"
            )

    async def test_nvidia_reports_empty_response_after_token_limit(self):
        FakeAsyncClient.responses = [
            response(
                200,
                {"choices": [{"message": {"content": None}, "finish_reason": "length"}]},
            )
        ]

        with self.assertRaisesRegex(ValueError, "agotó los tokens"):
            await ai_providers._call_openai_compatible(
                "nvidia", "test-key", "nvidia/nemotron-3.5-bolt-e4b", "test"
            )


class VideoScriptTests(unittest.IsolatedAsyncioTestCase):
    async def test_tiktok_script_uses_short_form_instructions_and_validates_output(self):
        response_json = (
            '{"ready":true,"clarifyingQuestion":"","title":"El secreto de este juego",'
            '"hook":"Este juego esconde algo que casi nadie ha visto.",'
            '"segments":[{"section":"Gancho","narration":"Mira este detalle.",'
            '"visualNotes":"Acercamiento rapido."},{"section":"Revelacion",'
            '"narration":"La pista estaba frente a nosotros.",'
            '"visualNotes":"Mostrar la escena."}],"callToAction":"Cual otro detalle viste?",'
            '"targetDurationSeconds":55}'
        )
        provider_call = AsyncMock(return_value=(response_json, "gemini-4-hydrogen"))

        with patch.object(ai_providers, "_call_provider", provider_call):
            script, model = await ai_providers.generate_video_script(
                "gemini",
                "test-key",
                "gemini-4-hydrogen",
                "Hazme un guion sobre los secretos de Hollow Knight",
                "tiktok",
                "es",
            )

        prompt = provider_call.await_args.args[3]
        self.assertIn("PLATAFORMA ELEGIDA: TIKTOK", prompt)
        self.assertIn("45-60 segundos", prompt)
        self.assertNotIn("Formato YouTube de video largo", prompt)
        self.assertTrue(script["ready"])
        self.assertEqual(script["targetDurationSeconds"], 55)
        self.assertEqual(model, "gemini-4-hydrogen")

    async def test_script_without_a_topic_returns_a_clarifying_question(self):
        response_json = (
            '{"ready":false,"clarifyingQuestion":"Sobre que tema quieres el guion?",'
            '"title":"","hook":"","segments":[],"callToAction":"","targetDurationSeconds":0}'
        )

        with patch.object(
            ai_providers,
            "_call_provider",
            AsyncMock(return_value=(response_json, "gpt-4.1")),
        ):
            script, _ = await ai_providers.generate_video_script(
                "openai", "test-key", "gpt-4.1", "Hazme un guion", "youtube", "es"
            )

        self.assertFalse(script["ready"])
        self.assertEqual(script["clarifyingQuestion"], "Sobre que tema quieres el guion?")
        self.assertEqual(script["segments"], [])

    def test_script_normalizer_rejects_invalid_duration(self):
        with self.assertRaisesRegex(ValueError, "objetivo del guion"):
            ai_providers.normalize_video_script(
                {
                    "ready": True,
                    "title": "Un titulo",
                    "hook": "Una apertura suficientemente clara.",
                    "segments": [
                        {"section": "Inicio", "narration": "Texto.", "visualNotes": ""},
                        {"section": "Cierre", "narration": "Final.", "visualNotes": ""},
                    ],
                    "callToAction": "Comenta.",
                    "targetDurationSeconds": 0,
                }
            )


if __name__ == "__main__":
    unittest.main()
