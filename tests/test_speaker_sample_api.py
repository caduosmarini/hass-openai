"""Coverage for authenticated playback through the Assist Speaker ID extension."""

from io import BytesIO
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
import wave

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer
from homeassistant.components import websocket_api
from homeassistant.exceptions import Unauthorized

from custom_components.hass_openai import speaker_enrollment
from custom_components.hass_openai.const import CONF_SPEAKER_ID_TOKEN, CONF_SPEAKER_ID_URL
from custom_components.hass_openai.panel_api import (
    _async_delete_voice,
    _async_voice_samples,
    async_register_panel_api,
)

_BUFFER = BytesIO()
with wave.open(_BUFFER, "wb") as _file:
    _file.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
    _file.writeframes(bytes(32000))
_WAV = _BUFFER.getvalue()


class SpeakerSampleApiTest(IsolatedAsyncioTestCase):
    async def test_extension_lists_every_index_and_reads_wav(self):
        async def metadata(request):
            self.assertEqual(request.headers["Authorization"], "Bearer local-test")
            return web.json_response({"samples": [
                {"index": 1, "speech_seconds": None, "has_audio": False},
                {"index": 0, "speech_seconds": 2.0, "has_audio": True, "internal": "ignored"},
            ]})

        async def audio(request):
            self.assertEqual(request.headers["Authorization"], "Bearer local-test")
            self.assertEqual(request.match_info["index"], "0")
            return web.Response(body=_WAV, content_type="audio/wav")

        app = web.Application()
        app.router.add_get("/api/speakers/cadu/samples", metadata)
        app.router.add_get("/api/speakers/cadu/samples/{index}/audio", audio)
        async with TestServer(app) as server, ClientSession() as session:
            options = {
                CONF_SPEAKER_ID_URL: str(server.make_url("/api/identify")),
                CONF_SPEAKER_ID_TOKEN: "local-test",
            }
            with patch.object(speaker_enrollment, "async_get_clientsession", return_value=session):
                self.assertEqual(await speaker_enrollment.async_list_voice_samples(None, options, "cadu"), [
                    {"index": 0, "speech_seconds": 2.0, "has_audio": True},
                    {"index": 1, "speech_seconds": None, "has_audio": False},
                ])
                self.assertEqual(
                    await speaker_enrollment.async_get_voice_sample_audio(None, options, "cadu", 0), _WAV
                )
                with patch.object(speaker_enrollment, "_MAX_PLAYBACK_BYTES", len(_WAV) - 1):
                    with self.assertRaisesRegex(ValueError, "limite"):
                        await speaker_enrollment.async_get_voice_sample_audio(None, options, "cadu", 0)

    async def test_stock_addon_reports_count_but_has_no_list_endpoint(self):
        async def speakers(request):
            return web.json_response([{"id": "cadu", "name": "Cadu", "samples": 3, "recordings": 2}])

        app = web.Application()
        app.router.add_get("/api/speakers", speakers)
        app.router.add_post("/api/speakers/cadu/samples", speakers)
        async with TestServer(app) as server, ClientSession() as session:
            options = {CONF_SPEAKER_ID_URL: str(server.make_url("/api/identify"))}
            with patch.object(speaker_enrollment, "async_get_clientsession", return_value=session):
                self.assertEqual(await speaker_enrollment.async_list_voices(None, options), [
                    {"id": "cadu", "name": "Cadu", "samples": 3, "stored_recordings": 2}
                ])
                self.assertIsNone(await speaker_enrollment.async_list_voice_samples(None, options, "cadu"))

    def test_remote_metadata_and_audio_websocket_require_admin(self):
        connection = SimpleNamespace(user=SimpleNamespace(is_admin=False))
        for message in ({"id": 1}, {"id": 1, "index": 0}):
            with self.assertRaises(Unauthorized):
                _async_voice_samples(None, connection, message)

    async def test_delete_uses_token_and_only_deletes_a_listed_sample_or_person(self):
        deleted = []

        async def metadata(request):
            self.assertEqual(request.headers["Authorization"], "Bearer local-test")
            return web.json_response({"samples": [{"index": 0, "has_audio": False}]})

        async def delete(request):
            self.assertEqual(request.headers["Authorization"], "Bearer local-test")
            deleted.append(request.path)
            return web.json_response({"deleted": "cadu"})

        app = web.Application()
        app.router.add_get("/api/speakers/cadu/samples", metadata)
        app.router.add_delete("/api/speakers/cadu/samples/{index}", delete)
        app.router.add_delete("/api/speakers/cadu", delete)
        async with TestServer(app) as server, ClientSession() as session:
            options = {
                CONF_SPEAKER_ID_URL: str(server.make_url("/api/identify")),
                CONF_SPEAKER_ID_TOKEN: "local-test",
            }
            with patch.object(speaker_enrollment, "async_get_clientsession", return_value=session):
                await speaker_enrollment.async_delete_voice(None, options, "cadu", 0)
                await speaker_enrollment.async_delete_voice(None, options, "cadu")
                with self.assertRaisesRegex(ValueError, "disponível"):
                    await speaker_enrollment.async_delete_voice(None, options, "cadu", 1)
                with self.assertRaisesRegex(ValueError, "inválido"):
                    await speaker_enrollment.async_delete_voice(None, options, "../cadu")
                with self.assertRaisesRegex(ValueError, "token"):
                    await speaker_enrollment.async_delete_voice(None, {}, "cadu")
        self.assertEqual(deleted, ["/api/speakers/cadu/samples/0", "/api/speakers/cadu"])

    def test_voice_and_sample_delete_require_admin(self):
        connection = SimpleNamespace(user=SimpleNamespace(is_admin=False))
        for message in ({"id": 1}, {"id": 1, "index": 0}):
            with self.assertRaises(Unauthorized):
                _async_delete_voice(None, connection, message)

    def test_panel_registers_voice_delete_websocket(self):
        hass = SimpleNamespace(data={})
        async_register_panel_api(hass)
        command = "hass_openai/panel/delete_voice"
        handler, schema = hass.data[websocket_api.DOMAIN][command]
        self.assertIs(handler, _async_delete_voice)
        message = {
            "id": 1,
            "type": command,
            "entry_id": "entry",
            "subentry_id": "stt-profile",
            "speaker_id": "cadu",
            "index": 0,
        }
        self.assertEqual(schema(message), message)
