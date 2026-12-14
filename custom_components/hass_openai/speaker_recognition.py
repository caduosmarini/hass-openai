"""Optional local speaker identification alongside speech transcription."""

import asyncio
from collections.abc import AsyncIterable, Awaitable, Callable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from io import BytesIO
from struct import iter_unpack
from typing import Any
import wave

from aiohttp import ClientError, ClientTimeout
from yarl import URL

from homeassistant.components import stt
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import CONF_SPEAKER_ID_TOKEN, CONF_SPEAKER_ID_URL

_RATE = 16000
_FRAME_BYTES = 640  # 20 ms, 16-bit mono PCM.
_MAX_BYTES = _RATE * 2 * 2
_MIN_BYTES = _RATE  # Let the server reject undersized or low-confidence samples.
_MIN_ENERGY = 150**2
_IDENTIFY_TIMEOUT = ClientTimeout(total=2)


@dataclass(frozen=True, slots=True)
class SpeakerRecognition:
    """The recognition result for one transcribed utterance."""

    text: str
    speaker_id: str | None = None
    name: str | None = None


# Assist processes STT and intent in the same pipeline task. No per-device cache.
_current: ContextVar[SpeakerRecognition | None] = ContextVar("hass_openai_speaker", default=None)


def take_speaker(text: str) -> SpeakerRecognition | None:
    """Consume the match only for the utterance that produced it."""
    result = _current.get()
    _current.set(None)
    return result if result is not None and result.text == text.strip() else None


def _supports_recognition(metadata: stt.SpeechMetadata) -> bool:
    return (
        metadata.format == stt.AudioFormats.WAV
        and metadata.codec == stt.AudioCodecs.PCM
        and metadata.sample_rate == stt.AudioSampleRates.SAMPLERATE_16000
        and metadata.bit_rate == stt.AudioBitRates.BITRATE_16
        and metadata.channel == stt.AudioChannels.CHANNEL_MONO
    )


async def _identify(
    hass: HomeAssistant, endpoint: URL, token: str, audio: bytes,
) -> tuple[str, str] | None:
    """Ask the configured enrollment service to compare the WAV prefix."""
    buffer = BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, _RATE, 0, "NONE", "not compressed"))
        wav.writeframes(audio)
    headers = {"Content-Type": "audio/wav"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        async with async_get_clientsession(hass).post(
            endpoint, data=buffer.getvalue(), headers=headers,
            allow_redirects=False, timeout=_IDENTIFY_TIMEOUT,
        ) as response:
            if response.status != 200:
                return None
            result = await response.json()
    except (ClientError, TimeoutError, ValueError):
        return None
    if not isinstance(result, dict):
        return None
    speaker_id = result.get("speaker")
    name = result.get("speaker_name") or speaker_id
    if (
        isinstance(speaker_id, str) and 0 < len(speaker_id) <= 64 and speaker_id.isprintable()
        and speaker_id.casefold() != "unknown"
        and isinstance(name, str) and 0 < len(name) <= 100 and name.isprintable()
    ):
        return speaker_id, name
    return None


async def async_transcribe_with_speaker(
    hass: HomeAssistant,
    options: Mapping[str, Any],
    metadata: stt.SpeechMetadata,
    stream: AsyncIterable[bytes],
    transcribe: Callable[[stt.SpeechMetadata, AsyncIterable[bytes]], Awaitable[stt.SpeechResult]],
) -> stt.SpeechResult:
    """Copy an initial speech sample and never wait for recognition at STT completion."""
    _current.set(None)
    configured_url = options.get(CONF_SPEAKER_ID_URL)
    if not configured_url or not _supports_recognition(metadata):
        return await transcribe(metadata, stream)
    try:
        endpoint = URL(configured_url)
    except (TypeError, ValueError):
        return await transcribe(metadata, stream)
    if (endpoint.scheme not in ("http", "https") or not endpoint.host
            or endpoint.user is not None or endpoint.query_string or endpoint.fragment):
        return await transcribe(metadata, stream)
    token = options.get(CONF_SPEAKER_ID_TOKEN) or ""
    pending: asyncio.Task[tuple[str, str] | None] | None = None

    async def sample() -> AsyncIterable[bytes]:
        nonlocal pending
        prefix = bytearray()
        heard_speech = False
        async for chunk in stream:
            if pending is None:
                prefix.extend(chunk)
                if not heard_speech:
                    offset = 0
                    while offset + _FRAME_BYTES <= len(prefix):
                        samples = iter_unpack("<h", prefix[offset:offset + _FRAME_BYTES])
                        if sum(value * value for (value,) in samples) >= (_FRAME_BYTES // 2) * _MIN_ENERGY:
                            heard_speech = True
                            break
                        offset += _FRAME_BYTES
                    del prefix[:offset]
                if heard_speech and len(prefix) >= _MAX_BYTES:
                    pending = asyncio.create_task(_identify(hass, endpoint, token, bytes(prefix[:_MAX_BYTES])))
                    prefix.clear()
            yield chunk
        if pending is None and heard_speech and len(prefix) >= _MIN_BYTES:
            pending = asyncio.create_task(_identify(hass, endpoint, token, bytes(prefix[:len(prefix) & ~1])))

    try:
        result = await transcribe(metadata, sample())
        if result.result == stt.SpeechResultState.SUCCESS and result.text:
            match = pending.result() if pending is not None and pending.done() else None
            _current.set(SpeakerRecognition(result.text.strip(), *(match or (None, None))))
        return result
    finally:
        if pending is not None and not pending.done():
            pending.cancel()
