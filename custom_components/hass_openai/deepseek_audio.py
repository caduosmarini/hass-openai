"""Native DeepSeek speech APIs."""

from collections.abc import AsyncGenerator, Mapping
from typing import Any

import httpx

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.httpx_client import get_async_client

from .providers import is_deepseek, resolve_provider_entry

DEEPSEEK_STT_MODEL = "deepseek-asr"
DEEPSEEK_TTS_VOICES = ("stella", "tide")
DEEPSEEK_MAX_AUDIO_BYTES = 8 * 1024 * 1024
_API_ROOT = "https://api.deepseek.com/v1/tools"
_AUDIO_TIMEOUT = 60.0


def uses_deepseek_audio(
    hass: HomeAssistant, entry: ConfigEntry, settings: Mapping[str, Any]
) -> bool:
    """Check selected provider capabilities without waiting for it to load."""
    try:
        provider = resolve_provider_entry(
            hass, entry, settings, "model", require_loaded=False
        )
    except HomeAssistantError:
        return False
    return is_deepseek(provider)


class DeepSeekAudioClient:
    """Use the official speech endpoints with the selected DeepSeek key."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Keep the audio provider fixed to the official DeepSeek endpoint."""
        if not is_deepseek(entry) or not (key := entry.data.get(CONF_API_KEY)):
            raise HomeAssistantError("Select a verified DeepSeek connection for speech")
        self._client = get_async_client(hass)
        self._headers = {"Authorization": f"Bearer {key}"}

    async def transcribe(self, audio: bytes, extension: str) -> str:
        """Send a complete WAV or Ogg Opus file and return the transcript."""
        if not audio or len(audio) > DEEPSEEK_MAX_AUDIO_BYTES:
            raise HomeAssistantError("DeepSeek requires an audio file up to 8 MiB")
        try:
            response = await self._client.post(
                f"{_API_ROOT}/asr",
                headers=self._headers,
                files={"file": (f"speech.{extension}", audio, f"audio/{extension}")},
                follow_redirects=False,
                timeout=_AUDIO_TIMEOUT,
            )
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as err:
            raise HomeAssistantError(
                f"DeepSeek transcription failed (HTTP {err.response.status_code})"
            ) from err
        except (httpx.HTTPError, ValueError) as err:
            raise HomeAssistantError("DeepSeek could not transcribe the audio") from err
        text = data.get("text") if isinstance(data, dict) else None
        if not isinstance(text, str):
            raise HomeAssistantError("DeepSeek returned an invalid transcript")
        return text.strip()

    async def synthesize(self, text: str, voice: str) -> bytes:
        """Synthesize complete text as a WAV file."""
        audio = b"".join([chunk async for chunk in self._stream_speech(text, voice, "wav")])
        if len(audio) <= 44 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
            raise HomeAssistantError("DeepSeek did not return WAV audio")
        return audio

    def stream_speech(self, text: str, voice: str) -> AsyncGenerator[bytes, None]:
        """Yield 24 kHz PCM audio as DeepSeek synthesizes it."""
        return self._stream_speech(text, voice, "pcm")

    async def _stream_speech(
        self, text: str, voice: str, audio_format: str
    ) -> AsyncGenerator[bytes, None]:
        """Request speech using the same endpoint for both output formats."""
        if voice not in DEEPSEEK_TTS_VOICES:
            raise HomeAssistantError("Select the DeepSeek voice Stella or Tide")
        if not text.strip():
            raise HomeAssistantError("DeepSeek requires text to synthesize")
        try:
            async with self._client.stream(
                "POST",
                f"{_API_ROOT}/tts",
                headers=self._headers,
                json={"text": text, "voice_id": voice, "format": audio_format},
                follow_redirects=False,
                timeout=_AUDIO_TIMEOUT,
            ) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes():
                    yield chunk
        except httpx.HTTPStatusError as err:
            raise HomeAssistantError(
                f"DeepSeek speech synthesis failed (HTTP {err.response.status_code})"
            ) from err
        except httpx.HTTPError as err:
            raise HomeAssistantError("DeepSeek could not generate speech") from err
