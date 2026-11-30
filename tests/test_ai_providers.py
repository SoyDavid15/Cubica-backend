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

    async def post(self, url, json):
        self.calls.append({"url": url, "json": json})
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


if __name__ == "__main__":
    unittest.main()
