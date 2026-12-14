"""Regression tests for the optional speaker recognition side channel."""

import asyncio
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from homeassistant.components import stt

from custom_components.hass_openai import speaker_recognition
from custom_components.hass_openai.const import CONF_SPEAKER_ID_URL

_METADATA = stt.SpeechMetadata(
    "pt-BR", stt.AudioFormats.WAV, stt.AudioCodecs.PCM,
    stt.AudioBitRates.BITRATE_16, stt.AudioSampleRates.SAMPLERATE_16000,
    stt.AudioChannels.CHANNEL_MONO,
)
_TEXT = "liga a luz"
_SPEECH = b"\xff\x14" * 16000
_CHUNKS = [b"\x00\x00" * 16000, _SPEECH, _SPEECH, _SPEECH]


class SpeakerRecognitionTest(IsolatedAsyncioTestCase):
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
