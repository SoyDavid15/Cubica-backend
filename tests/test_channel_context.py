import unittest
from unittest.mock import AsyncMock, patch

import httpx

from services import youtube


class FakeAsyncClient:
    responses = []
    calls = []
    headers = []

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return None

    async def get(self, url, headers=None):
        self.calls.append(url)
        self.headers.append(headers or {})
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def response(status_code, payload):
    return httpx.Response(status_code=status_code, json=payload)


def empty_comments():
    return response(200, {"items": []})


def playlist_item(video_id):
    return {
        "snippet": {"title": video_id, "publishedAt": "2026-01-01T00:00:00Z"},
        "contentDetails": {"videoId": video_id},
    }


def video_item(video_id, title, stats=None, description="Descripción real", privacy_status=None):
    item = {
        "id": video_id,
        "snippet": {
            "title": title,
            "description": description,
            "publishedAt": "2026-01-01T00:00:00Z",
            "tags": ["tecnología", "tutorial"],
        },
        "statistics": stats if stats is not None else {"viewCount": "100"},
        "contentDetails": {"duration": "PT1M30S"},
    }
    if privacy_status is not None:
        item["status"] = {"privacyStatus": privacy_status}
    return item


CHANNEL = {
    "id": "UC1234567890123456789012",
    "snippet": {
        "title": "Canal de prueba",
        "customUrl": "@canal",
        "description": "Descripción completa del canal",
        "publishedAt": "2020-01-01T00:00:00Z",
    },
    "statistics": {"subscriberCount": "1200", "videoCount": "3", "viewCount": "900"},
    "contentDetails": {"relatedPlaylists": {"uploads": "UPLOADS"}},
}


class ChannelContextTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        FakeAsyncClient.responses = []
        FakeAsyncClient.calls = []
        FakeAsyncClient.headers = []
        self.client_patch = patch.object(youtube.httpx, "AsyncClient", FakeAsyncClient)
        self.client_patch.start()
        self.resolve_patch = patch.object(
            youtube, "_resolve_channel", AsyncMock(return_value=CHANNEL)
        )
        self.resolve_patch.start()

    def tearDown(self):
        self.resolve_patch.stop()
        self.client_patch.stop()

    async def test_fetches_every_playlist_page_and_video_metadata(self):
        FakeAsyncClient.responses = [
            response(
                200,
                {
                    "items": [playlist_item("one"), playlist_item("two")],
                    "nextPageToken": "PAGE2",
                },
            ),
            response(200, {"items": [playlist_item("three")]}),
            response(
                200,
                {
                    "items": [
                        video_item("one", "Primer video", {"viewCount": "100", "likeCount": "5", "commentCount": "2"}),
                        video_item("two", "Segundo video", {"viewCount": "200", "likeCount": "8", "commentCount": "3"}),
                        video_item("three", "Tercer video", {"viewCount": "300", "likeCount": "10", "commentCount": "4"}),
                    ]
                },
            ),
            empty_comments(),
            empty_comments(),
            empty_comments(),
        ]

        result = await youtube.get_channel_context("@canal", "test-key")

        playlist_calls = [url for url in FakeAsyncClient.calls if "playlistItems" in url]
        self.assertEqual(len(playlist_calls), 2)
        self.assertIn("pageToken=PAGE2", playlist_calls[1])
        self.assertTrue(result["analysisComplete"])
        self.assertEqual(result["videosAnalyzed"], 3)
        self.assertEqual(
            result["publishedVideoTitles"],
            ["Primer video", "Segundo video", "Tercer video"],
        )
        self.assertEqual(result["recentVideos"][0]["durationSeconds"], 90)
        self.assertIn("Tercer video", result["about"])
        self.assertIn("Descripción completa del canal", result["about"])
        self.assertIn("Subtítulos descargados: 0", result["about"])
        self.assertEqual(result["commentsCoverage"]["videosRequested"], 3)

    async def test_hidden_metrics_stay_unavailable_instead_of_zero(self):
        FakeAsyncClient.responses = [
            response(200, {"items": [playlist_item("one")]}),
            response(200, {"items": [video_item("one", "Métricas ocultas")]}),
            empty_comments(),
        ]

        result = await youtube.get_channel_context("@canal", "test-key")

        self.assertIsNone(result["recentVideos"][0]["likes"])
        self.assertIsNone(result["recentVideos"][0]["comments"])
        self.assertIn("likes: no disponible", result["about"])
        self.assertIn("comentarios: no disponible", result["about"])
        self.assertIn("Engagement global no calculado", result["about"])

    async def test_unavailable_video_is_reported_as_incomplete_coverage(self):
        FakeAsyncClient.responses = [
            response(200, {"items": [playlist_item("one"), playlist_item("two")]}),
            response(200, {"items": [video_item("one", "Único video público")]}),
            empty_comments(),
        ]

        result = await youtube.get_channel_context("@canal", "test-key")

        self.assertFalse(result["analysisComplete"])
        self.assertEqual(result["videosAnalyzed"], 1)
        self.assertEqual(result["unavailableVideoCount"], 1)
        self.assertIn("INCOMPLETA: 1 IDs no disponibles", result["about"])

    async def test_failed_page_does_not_return_partial_analysis_as_complete(self):
        FakeAsyncClient.responses = [response(500, {"error": "temporary"})]

        result = await youtube.get_channel_context("@canal", "test-key")

        self.assertIn("error", result)
        self.assertNotIn("analysisComplete", result)
        self.assertIn("No se pudo completar", result["error"])

    async def test_oauth_uses_bearer_without_key_and_only_analyzes_public_videos(self):
        other_channel = {**CHANNEL, "id": "UC9999999999999999999999"}
        FakeAsyncClient.responses = [
            response(200, {"items": [other_channel, CHANNEL]}),
            response(
                200,
                {"items": [playlist_item("public"), playlist_item("private")]},
            ),
            response(
                200,
                {
                    "items": [
                        video_item("public", "Video público", privacy_status="public"),
                        video_item("private", "Video privado", privacy_status="private"),
                    ]
                },
            ),
            empty_comments(),
            response(200, {"items": []}),
        ]

        result = await youtube.get_my_channel_context(
            "google-access-token", CHANNEL["id"]
        )

        self.assertNotIn("error", result)
        self.assertEqual(result["channelId"], CHANNEL["id"])
        self.assertEqual(result["analysisScope"], "all-public-metadata")
        self.assertEqual(result["videosAnalyzed"], 1)
        self.assertEqual(result["recentVideos"][0]["title"], "Video público")
        self.assertNotIn("Video privado", result["about"])
        self.assertTrue(
            all(
                headers == {"Authorization": "Bearer google-access-token"}
                for headers in FakeAsyncClient.headers
            )
        )
        self.assertTrue(all("key=" not in url for url in FakeAsyncClient.calls))
        self.assertIn("mine=true", FakeAsyncClient.calls[0])
        self.assertIn("maxResults=50", FakeAsyncClient.calls[0])
        video_metadata_call = next(
            url for url in FakeAsyncClient.calls if "videos?part=snippet,statistics,contentDetails,status" in url
        )
        self.assertIn("part=snippet,statistics,contentDetails,status", video_metadata_call)
        self.assertEqual(result["captionsCoverage"]["videosChecked"], 1)

    async def test_oauth_invalid_or_expired_token_returns_401(self):
        FakeAsyncClient.responses = [response(401, {"error": {"message": "Invalid Credentials"}})]

        result = await youtube.get_my_channel_context("expired-token")

        self.assertEqual(result["statusCode"], 401)
        self.assertIn("no es válido o ha caducado", result["error"])
        self.assertNotIn("expired-token", result["error"])

    async def test_oauth_account_without_channel_returns_clear_400(self):
        FakeAsyncClient.responses = [response(200, {"items": []})]

        result = await youtube.get_my_channel_context("valid-token")

        self.assertEqual(result["statusCode"], 400)
        self.assertIn("no tiene ningún canal", result["error"])
        self.assertEqual(len(FakeAsyncClient.calls), 1)

    async def test_oauth_multiple_channels_require_selection_or_manual_fallback(self):
        other_channel = {**CHANNEL, "id": "UC9999999999999999999999"}
        FakeAsyncClient.responses = [
            response(200, {"items": [CHANNEL, other_channel]})
        ]

        result = await youtube.get_my_channel_context("valid-token")

        self.assertEqual(result["statusCode"], 400)
        self.assertIn("varios canales", result["error"])
        self.assertIn("channelId", result["error"])
        self.assertIn("manualmente", result["error"])
        self.assertEqual(len(FakeAsyncClient.calls), 1)

    async def test_oauth_insufficient_scope_returns_403(self):
        FakeAsyncClient.responses = [
            response(403, {"error": {"errors": [{"reason": "insufficientPermissions"}]}})
        ]

        result = await youtube.get_my_channel_context("token-without-scope")

        self.assertEqual(result["statusCode"], 403)
        self.assertIn("youtube.force-ssl", result["error"])

    async def test_fetches_and_parses_comment_and_caption_samples(self):
        videos = [{"id": "video1", "title": "Un tema real", "views": 500}]
        FakeAsyncClient.responses = [
            response(
                200,
                {
                    "items": [
                        {
                            "snippet": {
                                "topLevelComment": {
                                    "snippet": {
                                        "textDisplay": "Una pregunta &amp; otra",
                                        "likeCount": "3",
                                        "publishedAt": "2026-01-01T00:00:00Z",
                                    }
                                }
                            }
                        }
                    ]
                },
            ),
            response(
                200,
                {
                    "items": [
                        {
                            "id": "caption1",
                            "snippet": {
                                "status": "serving",
                                "language": "es",
                                "trackKind": "standard",
                            },
                        }
                    ]
                },
            ),
            httpx.Response(
                200,
                text="WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHola <b>mundo</b>\n",
            ),
        ]

        comments, comments_coverage = await youtube._fetch_comment_sample(
            FakeAsyncClient(), videos, api_key="test-key"
        )
        captions, captions_coverage = await youtube._fetch_caption_sample(
            FakeAsyncClient(), videos, access_token="oauth-token"
        )

        self.assertEqual(comments[0]["comments"][0]["text"], "Una pregunta & otra")
        self.assertEqual(comments_coverage["commentsFetched"], 1)
        self.assertEqual(captions[0]["text"], "Hola mundo")
        self.assertEqual(captions_coverage["tracksDownloaded"], 1)
        self.assertEqual(captions_coverage["quotaUnitsEstimated"], 250)
        self.assertTrue(all(
            headers == {"Authorization": "Bearer oauth-token"}
            for headers in FakeAsyncClient.headers[-2:]
        ))

    async def test_sample_network_errors_are_reported_without_aborting_analysis(self):
        videos = [{"id": "video1", "title": "Un tema real", "views": 500}]
        FakeAsyncClient.responses = [
            httpx.ConnectError("connection failed"),
            httpx.ReadTimeout("request timed out"),
        ]

        comments, comments_coverage = await youtube._fetch_comment_sample(
            FakeAsyncClient(), videos, api_key="test-key"
        )
        captions, captions_coverage = await youtube._fetch_caption_sample(
            FakeAsyncClient(), videos, access_token="oauth-token"
        )

        self.assertEqual(comments[0]["errorCode"], 0)
        self.assertEqual(comments_coverage["errorTypes"], ["ConnectError"])
        self.assertEqual(captions, [])
        self.assertEqual(captions_coverage["errorTypes"], ["ReadTimeout"])


if __name__ == "__main__":
    unittest.main()
