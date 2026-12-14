"""Regression coverage for private enrollment audio playback."""

from base64 import b64decode
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import Unauthorized

from custom_components.hass_openai import speaker_recordings
from custom_components.hass_openai.panel_api import _async_voice_recording


class SpeakerRecordingsTest(IsolatedAsyncioTestCase):
    async def test_playback_persists_and_is_scoped(self):
        with TemporaryDirectory() as directory:
            endpoint = "https://speaker.lan/api/identify"
            scope = speaker_recordings.recording_scope("entry", "stt", endpoint)
            hass = HomeAssistant(directory)
            store = speaker_recordings.SpeakerRecordings(hass)
            self.assertTrue(await store.async_add(scope, "cadu", b"sample"))

            reloaded = speaker_recordings.SpeakerRecordings(hass)
            metadata = (await reloaded.async_list(scope))["cadu"]
            self.assertEqual(set(metadata[0]), {"id", "at"})
            recording_id = metadata[0]["id"]
            self.assertEqual(b64decode(await reloaded.async_get(scope, recording_id)), b"sample")

            for other in (
                speaker_recordings.recording_scope("entry", "other-stt", endpoint),
                speaker_recordings.recording_scope("other-entry", "stt", endpoint),
                speaker_recordings.recording_scope("entry", "stt", "https://other.lan/api/identify"),
            ):
                self.assertEqual(await reloaded.async_list(other), {})
                self.assertIsNone(await reloaded.async_get(other, recording_id))
                self.assertFalse(await reloaded.async_remove(other, recording_id))

            file = Path(directory) / ".storage" / "hass_openai.speaker_recordings"
            self.assertEqual(file.stat().st_mode & 0o077, 0)
            self.assertTrue(await reloaded.async_remove(scope, recording_id))
            self.assertIsNone(await reloaded.async_get(scope, recording_id))

    async def test_global_limit_evicts_the_oldest_audio(self):
        with TemporaryDirectory() as directory, patch.object(speaker_recordings, "MAX_RECORDINGS", 2):
            store = speaker_recordings.SpeakerRecordings(HomeAssistant(directory))
            await store.async_add("scope-a", "cadu", b"first")
            oldest = (await store.async_list("scope-a"))["cadu"][0]["id"]
            await store.async_add("scope-b", "lucas", b"second")
            await store.async_add("scope-b", "lucas", b"third")
            self.assertIsNone(await store.async_get("scope-a", oldest))
            self.assertEqual(len((await store.async_list("scope-b"))["lucas"]), 2)

    async def test_removing_voice_purges_copies_only_from_its_service(self):
        with TemporaryDirectory() as directory:
            hass = HomeAssistant(directory)
            store = speaker_recordings.SpeakerRecordings(hass)
            await store.async_add("profile-a", "cadu", b"legacy")
            await store.async_add("profile-b", "cadu", b"legacy")
            await store.async_add("removed-profile", "cadu", b"sample", service_scope="server-a")
            await store.async_add("profile-a", "another", b"sample", service_scope="server-a")
            await store.async_add("profile-c", "cadu", b"sample", service_scope="server-b")

            await store.async_remove_voice("server-a", {"profile-a", "profile-b"}, "cadu")
            reloaded = speaker_recordings.SpeakerRecordings(hass)
            self.assertEqual(set(await reloaded.async_list("profile-a")), {"another"})
            self.assertEqual(await reloaded.async_list("profile-b"), {})
            self.assertEqual(await reloaded.async_list("removed-profile"), {})
            self.assertEqual(set(await reloaded.async_list("profile-c")), {"cadu"})

    def test_websocket_playback_and_delete_require_an_admin(self):
        connection = SimpleNamespace(user=SimpleNamespace(is_admin=False))
        for delete in (True, False):
            with self.assertRaises(Unauthorized):
                _async_voice_recording(None, connection, {"id": 1, "delete": delete})
