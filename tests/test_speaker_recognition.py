"""Regression tests for the optional speaker recognition side channel."""

import asyncio
from base64 import b64encode
import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer
from homeassistant.components import conversation, stt

from custom_components.hass_openai import speaker_enrollment, speaker_recognition
from custom_components.hass_openai.const import CONF_SPEAKER_ID_TOKEN, CONF_SPEAKER_ID_URL
from custom_components.hass_openai.conversation import OpenAIConversationEntity, _speaker_prompt

_METADATA = stt.SpeechMetadata(
    "pt-BR", stt.AudioFormats.WAV, stt.AudioCodecs.PCM,
    stt.AudioBitRates.BITRATE_16, stt.AudioSampleRates.SAMPLERATE_16000,
    stt.AudioChannels.CHANNEL_MONO,
)
_TEXT = "liga a luz"
_SPEECH = b"\xff\x14" * 16000
_CHUNKS = [b"\x00\x00" * 16000, _SPEECH, _SPEECH, _SPEECH]


class SpeakerRecognitionTest(IsolatedAsyncioTestCase):
    async def test_decisions_get_current_speaker_for_triage_and_action(self):
        request = "Desliga meu aquecedor."
        speaker = speaker_recognition.SpeakerRecognition(request, "cadu", "Cadu")
        entity = SimpleNamespace(hass=None, entry=None, subentry=SimpleNamespace(data={}))
        entity._async_get_decision_answers = OpenAIConversationEntity._async_get_decision_answers.__get__(entity)
        evaluate = OpenAIConversationEntity._routing_evaluator(entity, None, .51, .51, speaker=speaker)
        provider = SimpleNamespace()
        caller = AsyncMock(return_value={})
        with (
            patch("custom_components.hass_openai.conversation.resolve_provider_entry", return_value=provider),
            patch("custom_components.hass_openai.conversation.is_deepseek", return_value=False),
            patch("custom_components.hass_openai.conversation.default_decision_model", return_value="decisions"),
            patch("custom_components.hass_openai.conversation.async_evaluate_provider_questions", caller),
        ):
            for question in ("_hass_openai_triage", "_hass_openai_route"):
                questions = {question: {"type": "choice", "instructions": "Choose the option."}}
                await evaluate(json.dumps({
                    "request": request, "origin_room": "Bedroom", "agent_prompt": "Device catalog",
                }), questions)
                _, _, evidence, actual = caller.await_args.args
                self.assertEqual(json.loads(evidence), {
                    "request": request, "recognized_speaker": "Cadu",
                    "origin_room": "Bedroom", "agent_prompt": "Device catalog",
                })
                self.assertIn("first-person ownership", actual[question]["instructions"])
                self.assertEqual(questions[question]["instructions"], "Choose the option.")

            await entity._async_get_decision_answers(
                request, questions, speaker=speaker_recognition.SpeakerRecognition(request),
            )
            self.assertEqual(caller.await_args.args[2], request)

    def test_provides_the_recognition_result_as_context_for_this_turn(self):
        recognized = speaker_recognition.SpeakerRecognition(_TEXT, "cadu", "Cadu")
        unknown = speaker_recognition.SpeakerRecognition(_TEXT)
        self.assertIn('matched the current speaker to the enrolled voice "Cadu"', _speaker_prompt(recognized))
        self.assertIn("did not identify the current speaker", _speaker_prompt(unknown))
        self.assertNotIn("Cadu", _speaker_prompt(unknown))
        self.assertEqual(_speaker_prompt(None), "")

    def test_followups_know_where_an_earlier_voice_match_came_from(self):
        hass = SimpleNamespace(data={})
        chat = conversation.ChatLog(hass, "first-conversation")
        recognized = speaker_recognition.SpeakerRecognition(_TEXT, "cadu", "Cadu")
        previous = speaker_recognition.speaker_turn_history
        self.assertEqual(previous(chat, "agent", "user", recognized), ())

        for followup in (speaker_recognition.SpeakerRecognition("quem eu sou?"), None):
            prompt = _speaker_prompt(followup, previous(chat, "agent", "user", followup))
            self.assertIn('{"status": "recognized", "name": "Cadu"}', prompt)
            self.assertIn("An unknown current voice does not invalidate an earlier match", prompt)
            self.assertIn("Treat the current speaker as unknown", prompt)
            self.assertNotIn("Use this name for the current speaker", prompt)
        next_recognized = speaker_recognition.SpeakerRecognition(_TEXT, "lucas", "Lucas")
        self.assertEqual(previous(chat, "agent", "user", next_recognized), (
            {"status": "recognized", "name": "Cadu"},
            {"status": "unknown"},
            {"status": "unavailable"},
        ))

        self.assertEqual(previous(chat, "agent", "different-user", None), ())
        self.assertEqual(previous(chat, "another-agent", "user", None), ())
        next_chat = conversation.ChatLog(hass, "next-conversation")
        self.assertEqual(previous(next_chat, "agent", "user", None), ())

    async def test_chime_is_trimmed_and_enrollment_keeps_full_utterance(self):
        chime = b"\xff\x7f" * 8000
        tail = b"\xff\x33" * 48000
        full = chime + _SPEECH * 2 + tail
        chunks = (full[:7001], full[7001:16537], full[16537:88001], full[88001:])
        started = asyncio.Event()

        async def stream():
            for chunk in chunks:
                yield chunk
                await asyncio.sleep(0)

        async def transcribe(metadata, audio):
            self.assertEqual(b"".join([chunk async for chunk in audio]), full)
            await asyncio.wait_for(started.wait(), timeout=1)
            return stt.SpeechResult(_TEXT, stt.SpeechResultState.SUCCESS)

        async def identify(hass, url, token, audio):
            self.assertEqual(audio, _SPEECH * 2)
            started.set()
            return "cadu", "Cadu"

        with (
            patch.object(speaker_recognition, "_identify", identify),
            patch.object(speaker_recognition, "_history_capture_active", return_value=True),
        ):
            await speaker_recognition.async_transcribe_with_speaker(
                None, {CONF_SPEAKER_ID_URL: "http://speaker.local/api/identify"},
                _METADATA, stream(), transcribe, profile=("entry", "stt"),
            )
        result = speaker_recognition.take_speaker(_TEXT)
        self.assertEqual(result.name, "Cadu")
        self.assertEqual(result.pcm, _SPEECH * 2 + tail)

    async def _transcribe(self, recognition_started: asyncio.Event, *, enabled: bool = True):
        async def stream():
            for chunk in _CHUNKS:
                yield chunk
                await asyncio.sleep(0)

        async def transcribe(metadata, audio):
            self.assertEqual([chunk async for chunk in audio], _CHUNKS)
            if enabled:
                await asyncio.wait_for(recognition_started.wait(), timeout=1)
            return stt.SpeechResult(_TEXT, stt.SpeechResultState.SUCCESS)

        return await speaker_recognition.async_transcribe_with_speaker(
            None,
            {CONF_SPEAKER_ID_URL: "http://speaker.local/api/identify"} if enabled else {},
            _METADATA, stream(), transcribe,
        )

    async def test_prefix_and_result_belong_to_one_utterance(self):
        started = asyncio.Event()

        async def identify(hass, url, token, audio):
            self.assertEqual(audio, _SPEECH * 2)
            started.set()
            return "cadu", "Cadu"

        with patch.object(speaker_recognition, "_identify", identify):
            self.assertEqual((await self._transcribe(started)).text, _TEXT)
            self.assertEqual(speaker_recognition.take_speaker(_TEXT).name, "Cadu")
            self.assertIsNone(speaker_recognition.take_speaker(_TEXT))
            await self._transcribe(started, enabled=False)
            self.assertIsNone(speaker_recognition.take_speaker(_TEXT))

    async def test_slow_identification_does_not_delay_transcription(self):
        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def identify(*_):
            started.set()
            try:
                await asyncio.Future()
            finally:
                cancelled.set()

        with patch.object(speaker_recognition, "_identify", identify):
            async with asyncio.timeout(1):
                self.assertEqual((await self._transcribe(started)).text, _TEXT)
                self.assertIsNone(speaker_recognition.take_speaker(_TEXT).name)
                await cancelled.wait()

    async def test_recent_sample_is_scoped_to_agent_and_expires(self):
        hass = SimpleNamespace(data={})
        agent = ("entry", "conversation")
        profile = ("entry", "stt")
        speaker = speaker_recognition.SpeakerRecognition(
            _TEXT, pcm=_SPEECH, transcription_profile=profile
        )
        with patch.object(speaker_recognition, "async_call_later") as later:
            key = speaker_recognition.remember_speaker_sample(hass, speaker, agent)
            self.assertIsNone(speaker_recognition.get_speaker_sample(hass, key, ("entry", "other")))
            source, audio = speaker_recognition.get_speaker_sample(hass, key, agent)
            self.assertEqual(source, profile)
            self.assertEqual(audio[44:], _SPEECH)
            later.call_args.args[2](None)
            self.assertIsNone(speaker_recognition.get_speaker_sample(hass, key, agent))

    async def test_enrollment_reuses_existing_voice(self):
        hass = SimpleNamespace(data={})
        options = {CONF_SPEAKER_ID_URL: "http://speaker.local/api/identify"}
        audio = speaker_recognition._wav_sample(_SPEECH)
        with patch.object(speaker_enrollment, "_request") as request:
            request.side_effect = [[{"id": "abc", "name": "Cadu", "samples": 1}], {}]
            await speaker_enrollment.async_enroll_voice(hass, options, " cadu ", audio)
            self.assertEqual(request.call_count, 2)
            request.assert_awaited_with(hass, options, "POST", "speakers/abc/samples", audio=audio)

    async def test_new_voice_sends_valid_wav_and_authentication(self):
        hass = SimpleNamespace(data={})
        audio = speaker_recognition._wav_sample(_SPEECH)
        decoded = speaker_enrollment.decode_sample(b64encode(audio).decode())
        paths = []

        async def handle(request):
            self.assertEqual(request.headers.get("Authorization"), "Bearer local-test")
            paths.append(request.method)
            if request.method == "GET":
                return web.json_response([])
            if request.method == "PUT":
                self.assertEqual(await request.json(), {"name": "Cadu"})
            if request.method == "POST":
                self.assertEqual(request.content_type, "audio/wav")
                self.assertEqual(await request.read(), audio)
            return web.json_response({})

        app = web.Application()
        app.router.add_get("/api/speakers", handle)
        app.router.add_put("/api/speakers/{speaker}", handle)
        app.router.add_post("/api/speakers/{speaker}/samples", handle)
        async with TestServer(app) as server, ClientSession() as session:
            with patch.object(speaker_enrollment, "async_get_clientsession", return_value=session):
                await speaker_enrollment.async_enroll_voice(
                    hass, {
                        CONF_SPEAKER_ID_URL: str(server.make_url("/api/identify")),
                        CONF_SPEAKER_ID_TOKEN: "local-test",
                    }, " Cadu ", decoded,
                )
        self.assertEqual(paths, ["GET", "PUT", "POST"])
