"""Optional local speaker identification alongside speech transcription."""

import asyncio
from collections import deque
from collections.abc import AsyncIterable, Awaitable, Callable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from io import BytesIO
from struct import iter_unpack
from typing import Any
from uuid import uuid4
import wave
from weakref import finalize

from aiohttp import ClientError, ClientTimeout
from yarl import URL

from homeassistant.components import conversation, stt
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later

from .const import CONF_SPEAKER_ID_TOKEN, CONF_SPEAKER_ID_URL, DOMAIN
from .conversation_history import history_limit
from .speaker_enrollment import MAX_STORED_RECORDING_BYTES, speaker_endpoint
from .speaker_recordings import recording_service_scope

_RATE = 16000
_FRAME_BYTES = 640  # 20 ms, 16-bit mono PCM.
_MAX_BYTES = _RATE * 2 * 2
_LEADING_SKIP_BYTES = _RATE  # First 500 ms of capture, at 16 kHz and 16 bits.
_MAX_HISTORY_PCM_BYTES = MAX_STORED_RECORDING_BYTES - 44
_HISTORY_PCM_BUDGET = 16 * 1024 * 1024
_MIN_BYTES = _RATE  # Let the server reject undersized or low-confidence samples.
_MIN_ENERGY = 150**2
_IDENTIFY_TIMEOUT = ClientTimeout(total=2)
_SAMPLES_KEY = "hass_openai_recent_speaker_samples"
_CONVERSATION_SPEAKERS_KEY = "hass_openai_conversation_speakers"
_MAX_RECENT_SAMPLES = 32
_SAMPLE_TTL = 600
CONF_SPEAKER_HISTORY_SAMPLES = "speaker_history_samples"


@dataclass(frozen=True, slots=True)
class SpeakerRecognition:
    """The recognition result for one transcribed utterance."""

    text: str
    speaker_id: str | None = None
    name: str | None = None
    pcm: bytes | None = None
    transcription_profile: tuple[str, str] | None = None
    speaker_source: str | None = None


def speaker_policy_source(options: Mapping[str, Any]) -> str | None:
    """Scope a permission identity to its authenticated identifier instance."""
    if not options.get(CONF_SPEAKER_ID_TOKEN):
        return None
    try:
        return recording_service_scope(str(speaker_endpoint(options.get(CONF_SPEAKER_ID_URL, ""))))
    except ValueError:
        return None


# Assist processes STT and intent in the same pipeline task. No per-device cache.
_current: ContextVar[SpeakerRecognition | None] = ContextVar("hass_openai_speaker", default=None)


def take_speaker(text: str) -> SpeakerRecognition | None:
    """Consume the match only for the utterance that produced it."""
    result = _current.get()
    _current.set(None)
    return result if result is not None and result.text == text.strip() else None


def speaker_turn_history(
    chat_log: conversation.ChatLog,
    profile_id: str,
    user_id: str | None,
    result: SpeakerRecognition | None,
) -> tuple[dict[str, str], ...]:
    """Record speaker outcomes in order for the lifetime of this chat log."""
    histories = chat_log.hass.data.setdefault(_CONVERSATION_SPEAKERS_KEY, {})
    key = (id(chat_log), profile_id, user_id)
    turns = histories.get(key)
    if turns is None:
        if result is None:
            return ()
        turns = histories[key] = deque(maxlen=8)
        finalize(chat_log, histories.pop, key, None)
    previous = tuple(turns)
    if result is not None and result.name:
        turns.append({"status": "recognized", "name": result.name})
    else:
        turns.append({"status": "unknown" if result is not None else "unavailable"})
    return previous


def _history_capture_active(hass: HomeAssistant) -> bool:
    return any(
        subentry.subentry_type == conversation.DOMAIN
        and subentry.data.get(CONF_SPEAKER_HISTORY_SAMPLES) is True
        and history_limit(subentry.data)
        for entry in hass.config_entries.async_entries(DOMAIN)
        for subentry in entry.subentries.values()
    )


def _supports_recognition(metadata: stt.SpeechMetadata) -> bool:
    return (
        metadata.format == stt.AudioFormats.WAV
        and metadata.codec == stt.AudioCodecs.PCM
        and metadata.sample_rate == stt.AudioSampleRates.SAMPLERATE_16000
        and metadata.bit_rate == stt.AudioBitRates.BITRATE_16
        and metadata.channel == stt.AudioChannels.CHANNEL_MONO
    )


def _wav_sample(audio: bytes) -> bytes:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, _RATE, 0, "NONE", "not compressed"))
        wav.writeframes(audio)
    return buffer.getvalue()


def remember_speaker_sample(
    hass: HomeAssistant, result: SpeakerRecognition, agent: tuple[str, str],
) -> str | None:
    """Hold a complete utterance in memory for manual enrollment."""
    if not result.pcm or result.transcription_profile is None:
        return None
    samples = hass.data.setdefault(_SAMPLES_KEY, {})
    total_bytes = sum(len(value[2]) for value in samples.values())
    while samples and (
        len(samples) >= _MAX_RECENT_SAMPLES
        or total_bytes + len(result.pcm) > _HISTORY_PCM_BUDGET
    ):
        total_bytes -= len(next(iter(samples.values()))[2])
        forget_speaker_sample(hass, next(iter(samples)))
    key = uuid4().hex

    def expire(_now: Any) -> None:
        samples.pop(key, None)

    samples[key] = (
        agent, result.transcription_profile, result.pcm,
        async_call_later(hass, _SAMPLE_TTL, expire),
    )
    return key


def get_speaker_sample(
    hass: HomeAssistant, key: str, agent: tuple[str, str],
) -> tuple[tuple[str, str], bytes] | None:
    stored = hass.data.get(_SAMPLES_KEY, {}).get(key)
    if stored and stored[0] == agent:
        return stored[1], _wav_sample(stored[2])
    return None


def forget_speaker_sample(hass: HomeAssistant, key: str) -> None:
    if stored := hass.data.get(_SAMPLES_KEY, {}).pop(key, None):
        stored[3]()


def clear_speaker_samples(hass: HomeAssistant, agent: tuple[str, str]) -> None:
    samples = hass.data.get(_SAMPLES_KEY, {})
    for key, stored in tuple(samples.items()):
        if stored[0] == agent:
            forget_speaker_sample(hass, key)


async def _identify(
    hass: HomeAssistant, endpoint: URL, token: str, audio: bytes,
) -> tuple[str, str] | None:
    """Ask the configured enrollment service to compare the WAV prefix."""
    headers = {"Content-Type": "audio/wav"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        async with async_get_clientsession(hass).post(
            endpoint, data=_wav_sample(audio), headers=headers,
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
    *, profile: tuple[str, str] | None = None,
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
    history_audio = bytearray() if profile and _history_capture_active(hass) else None
    complete = heard_speech = False

    async def sample() -> AsyncIterable[bytes]:
        nonlocal pending, history_audio, complete, heard_speech
        prefix = bytearray()
        skip = _LEADING_SKIP_BYTES
        async for chunk in stream:
            discarded = min(skip, len(chunk))
            skip -= discarded
            trimmed = memoryview(chunk)[discarded:]
            if history_audio is not None:
                if len(history_audio) + len(trimmed) > _MAX_HISTORY_PCM_BYTES:
                    history_audio = None
                else:
                    history_audio.extend(trimmed)
            if pending is None and trimmed:
                prefix.extend(trimmed)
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
                    pending = asyncio.create_task(
                        _identify(hass, endpoint, token, bytes(prefix[:_MAX_BYTES]))
                    )
                    prefix.clear()
            yield chunk
        if pending is None and heard_speech and len(prefix) >= _MIN_BYTES:
            pending = asyncio.create_task(_identify(hass, endpoint, token, bytes(prefix[:len(prefix) & ~1])))
        complete = True

    try:
        result = await transcribe(metadata, sample())
        if result.result == stt.SpeechResultState.SUCCESS and result.text:
            match = pending.result() if pending is not None and pending.done() else None
            _current.set(SpeakerRecognition(
                result.text.strip(), *(match or (None, None)),
                pcm=bytes(history_audio[:len(history_audio) & ~1])
                if complete and heard_speech and history_audio and len(history_audio) >= _RATE * 2
                else None,
                transcription_profile=profile,
                speaker_source=speaker_policy_source(options) if match else None,
            ))
        return result
    finally:
        if pending is not None and not pending.done():
            pending.cancel()
