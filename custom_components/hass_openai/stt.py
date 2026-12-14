"""Speech-to-text support for OpenAI and ElevenLabs."""

from collections.abc import AsyncIterable, Mapping
import io
import logging
from typing import TYPE_CHECKING, Any, override
import wave

import httpx
from openai import OpenAIError, omit

from homeassistant.components import stt
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import CONF_PROMPT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    CONF_CHAT_MODEL,
    CONF_ELEVENLABS_API_KEY,
    CONF_PROVIDER,
    CONF_STT_LANGUAGE_MODE,
    CONF_STT_PREFERRED_LANGUAGE,
    CONF_STT_SECONDARY_LANGUAGE,
    DEFAULT_ELEVENLABS_STT_MODEL,
    DEFAULT_STT_MODEL,
    DEFAULT_STT_PROMPT,
    DOMAIN,
    GPT_TRANSCRIBE_MODEL,
    PROVIDER_ELEVENLABS,
    SCRIBE_V3_MODEL,
    STT_LANGUAGE_AUTO,
    STT_LANGUAGE_PREFERRED,
)
from .deepseek_audio import (
    DEEPSEEK_MAX_AUDIO_BYTES,
    DeepSeekAudioClient,
    uses_deepseek_audio,
)
from .elevenlabs import ElevenLabsClient
from .entity import OpenAIBaseLLMEntity
from .providers import is_deepseek, resolve_provider_entry
from .speaker_recognition import async_transcribe_with_speaker

if TYPE_CHECKING:
    from . import OpenAIConfigEntry

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0

# https://elevenlabs.io/docs/overview/capabilities/speech-to-text
_ELEVENLABS_LANGUAGES = (
    "af am ar hy as ast az be bn bs bg my yue ca ceb ny hr cs da nl en et fil fi "
    "fr ff gl lg ka de el gu ha he hi hu is ig id ga it ja jv kea kn kk km ko ku "
    "ky lo lv ln lt luo lb mk ms ml mt zh mi mr mn ne nso no oc or ps fa pl pt "
    "pt-BR pt-PT pa ro ru sr sn sd si sk sl so es sw sv ta tg te th tr uk umb "
    "ur uz vi cy wo xh zu"
).split()
# https://api-docs.deepseek.com/guides/asr/
_DEEPSEEK_LANGUAGES = (
    "zh-CN zh-HK en-US en-GB ja-JP ko-KR de-DE fr-FR es-ES es-MX pt-BR pt-PT "
    "it-IT ru-RU ar-SA hi-IN id-ID vi-VN th-TH tr-TR ms-MY fil-PH pl-PL hu-HU"
).split()
_DEEPSEEK_WAV_RATES = {8000, 16000, 22050, 24000, 32000, 44100, 48000}


def _transcription_languages(
    options: Mapping[str, Any], assist_language: str
) -> list[str]:
    """Return unique language hints in primary-first order."""
    mode = options.get(CONF_STT_LANGUAGE_MODE)
    if mode == STT_LANGUAGE_AUTO:
        return []

    locales = [assist_language]
    if mode == STT_LANGUAGE_PREFERRED:
        locales = [
            options.get(CONF_STT_PREFERRED_LANGUAGE) or assist_language,
            options.get(CONF_STT_SECONDARY_LANGUAGE),
        ]
    return list(
        dict.fromkeys(locale.partition("-")[0].lower() for locale in locales if locale)
    )


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: OpenAIConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up STT entities."""
    for subentry in config_entry.subentries.values():
        if subentry.subentry_type != "stt":
            continue

        entity = (
            ElevenLabsSTTEntity(hass, config_entry, subentry)
            if subentry.data.get(CONF_PROVIDER) == PROVIDER_ELEVENLABS
            else OpenAISTTEntity(config_entry, subentry)
        )
        async_add_entities([entity], config_subentry_id=subentry.subentry_id)


class AudioStreamSTTEntity(stt.SpeechToTextEntity):
    """STT entity that accepts WAV or Ogg audio from Home Assistant."""

    @property
    @override
    def supported_formats(self) -> list[stt.AudioFormats]:
        """Return a list of supported formats."""
        return [stt.AudioFormats.WAV, stt.AudioFormats.OGG]

    @property
    @override
    def supported_codecs(self) -> list[stt.AudioCodecs]:
        """Return a list of supported codecs."""
        return [stt.AudioCodecs.PCM, stt.AudioCodecs.OPUS]

    @property
    @override
    def supported_bit_rates(self) -> list[stt.AudioBitRates]:
        """Return a list of supported bit rates."""
        return [
            stt.AudioBitRates.BITRATE_8,
            stt.AudioBitRates.BITRATE_16,
            stt.AudioBitRates.BITRATE_24,
            stt.AudioBitRates.BITRATE_32,
        ]

    @property
    @override
    def supported_sample_rates(self) -> list[stt.AudioSampleRates]:
        """Return a list of supported sample rates."""
        return [
            stt.AudioSampleRates.SAMPLERATE_8000,
            stt.AudioSampleRates.SAMPLERATE_11000,
            stt.AudioSampleRates.SAMPLERATE_16000,
            stt.AudioSampleRates.SAMPLERATE_18900,
            stt.AudioSampleRates.SAMPLERATE_22000,
            stt.AudioSampleRates.SAMPLERATE_32000,
            stt.AudioSampleRates.SAMPLERATE_37800,
            stt.AudioSampleRates.SAMPLERATE_44100,
            stt.AudioSampleRates.SAMPLERATE_48000,
        ]

    @property
    @override
    def supported_channels(self) -> list[stt.AudioChannels]:
        """Return a list of supported channels."""
        return [stt.AudioChannels.CHANNEL_MONO, stt.AudioChannels.CHANNEL_STEREO]


async def _async_read_audio(
    stream: AsyncIterable[bytes], *, maximum: int | None = None
) -> bytes:
    """Collect the audio chunks received from Home Assistant."""
    audio = bytearray()
    async for chunk in stream:
        if maximum is not None and len(audio) + len(chunk) > maximum:
            raise HomeAssistantError("DeepSeek requires an audio file up to 8 MiB")
        audio.extend(chunk)
    return bytes(audio)


def _add_wav_header(audio: bytes, metadata: stt.SpeechMetadata) -> bytes:
    """Wrap raw PCM frames in a WAV container."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(metadata.channel.value)
        wav.setsampwidth(metadata.bit_rate.value // 8)
        wav.setframerate(metadata.sample_rate.value)
        wav.writeframes(audio)
    return buffer.getvalue()


class OpenAISTTEntity(AudioStreamSTTEntity, OpenAIBaseLLMEntity):
    """OpenAI Speech to text entity."""

    @property
    @override
    def supported_bit_rates(self) -> list[stt.AudioBitRates]:
        """DeepSeek's WAV endpoint requires 16-bit PCM."""
        if uses_deepseek_audio(self.hass, self.entry, self.subentry.data):
            return [stt.AudioBitRates.BITRATE_16]
        return super().supported_bit_rates

    @property
    @override
    def supported_sample_rates(self) -> list[stt.AudioSampleRates]:
        """Advertise rates the selected provider can handle."""
        if uses_deepseek_audio(self.hass, self.entry, self.subentry.data):
            return [
                rate for rate in stt.AudioSampleRates if rate.value in _DEEPSEEK_WAV_RATES
            ]
        return super().supported_sample_rates

    @property
    @override
    def supported_languages(self) -> list[str]:
        """Return a list of supported languages."""
        if uses_deepseek_audio(self.hass, self.entry, self.subentry.data):
            return _DEEPSEEK_LANGUAGES
        # https://developers.openai.com/api/docs/guides/speech-to-text#supported-languages
        # The model may also transcribe the audio in other
        # languages but with lower quality
        return [
            "af-ZA",  # Afrikaans
            "ar-SA",  # Arabic
            "hy-AM",  # Armenian
            "az-AZ",  # Azerbaijani
            "be-BY",  # Belarusian
            "bs-BA",  # Bosnian
            "bg-BG",  # Bulgarian
            "ca-ES",  # Catalan
            "zh-CN",  # Chinese (Mandarin)
            "hr-HR",  # Croatian
            "cs-CZ",  # Czech
            "da-DK",  # Danish
            "nl-NL",  # Dutch
            "en-US",  # English
            "et-EE",  # Estonian
            "fi-FI",  # Finnish
            "fr-FR",  # French
            "gl-ES",  # Galician
            "de-DE",  # German
            "el-GR",  # Greek
            "he-IL",  # Hebrew
            "hi-IN",  # Hindi
            "hu-HU",  # Hungarian
            "is-IS",  # Icelandic
            "id-ID",  # Indonesian
            "it-IT",  # Italian
            "ja-JP",  # Japanese
            "kn-IN",  # Kannada
            "kk-KZ",  # Kazakh
            "ko-KR",  # Korean
            "lv-LV",  # Latvian
            "lt-LT",  # Lithuanian
            "mk-MK",  # Macedonian
            "ms-MY",  # Malay
            "mr-IN",  # Marathi
            "mi-NZ",  # Maori
            "ne-NP",  # Nepali
            "no-NO",  # Norwegian
            "fa-IR",  # Persian
            "pl-PL",  # Polish
            "pt-BR",  # Brazilian Portuguese
            "pt-PT",  # European Portuguese
            "ro-RO",  # Romanian
            "ru-RU",  # Russian
            "sr-RS",  # Serbian
            "sk-SK",  # Slovak
            "sl-SI",  # Slovenian
            "es-ES",  # Spanish
            "sw-KE",  # Swahili
            "sv-SE",  # Swedish
            "fil-PH",  # Tagalog (Filipino)
            "ta-IN",  # Tamil
            "th-TH",  # Thai
            "tr-TR",  # Turkish
            "uk-UA",  # Ukrainian
            "ur-PK",  # Urdu
            "vi-VN",  # Vietnamese
            "cy-GB",  # Welsh
        ]

    @override
    async def async_process_audio_stream(
        self, metadata: stt.SpeechMetadata, stream: AsyncIterable[bytes]
    ) -> stt.SpeechResult:
        return await async_transcribe_with_speaker(
            self.hass, self.subentry.data, metadata, stream, self._async_transcribe_stream,
            profile=(self.entry.entry_id, self.subentry.subentry_id),
        )

    async def _async_transcribe_stream(
        self, metadata: stt.SpeechMetadata, stream: AsyncIterable[bytes]
    ) -> stt.SpeechResult:
        """Process an audio stream to STT service."""
        options = self.subentry.data
        try:
            provider_entry = resolve_provider_entry(
                self.hass, self.entry, options, "model"
            )
        except HomeAssistantError:
            _LOGGER.warning("Could not select the configured transcription provider")
            return stt.SpeechResult(None, stt.SpeechResultState.ERROR)

        if is_deepseek(provider_entry):
            try:
                audio_data = await _async_read_audio(
                    stream, maximum=DEEPSEEK_MAX_AUDIO_BYTES
                )
                if audio_data and metadata.format == stt.AudioFormats.WAV and not (
                    audio_data.startswith(b"RIFF") and audio_data[8:12] == b"WAVE"
                ):
                    audio_data = _add_wav_header(audio_data, metadata)
                text = await DeepSeekAudioClient(self.hass, provider_entry).transcribe(
                    audio_data, metadata.format.value
                )
            except HomeAssistantError as err:
                _LOGGER.warning("%s", err)
            else:
                if text:
                    return stt.SpeechResult(text, stt.SpeechResultState.SUCCESS)
            return stt.SpeechResult(None, stt.SpeechResultState.ERROR)

        audio_data = await _async_read_audio(stream)
        if metadata.format == stt.AudioFormats.WAV:
            audio_data = _add_wav_header(audio_data, metadata)

        client = provider_entry.runtime_data
        model = options.get(CONF_CHAT_MODEL, DEFAULT_STT_MODEL)
        languages = _transcription_languages(options, metadata.language)
        language = languages[0] if languages else None
        language_candidates = (
            [code for code in languages if len(code) == 2]
            if model == GPT_TRANSCRIBE_MODEL
            else []
        )
        diarize = model == "gpt-4o-transcribe-diarize"
        prompt = omit if diarize else options.get(CONF_PROMPT, DEFAULT_STT_PROMPT)

        try:
            response = await client.audio.transcriptions.create(
                model=model,
                file=(f"a.{metadata.format.value}", audio_data),
                response_format="json",
                language=language
                if model != GPT_TRANSCRIBE_MODEL and language
                else omit,
                languages=language_candidates or omit,
                prompt=prompt,
                chunking_strategy="auto" if diarize else omit,
            )
        except OpenAIError:
            _LOGGER.exception("Error during STT")
        else:
            if response.text:
                return stt.SpeechResult(
                    response.text,
                    stt.SpeechResultState.SUCCESS,
                )

        return stt.SpeechResult(None, stt.SpeechResultState.ERROR)


class ElevenLabsSTTEntity(AudioStreamSTTEntity):
    """ElevenLabs speech recognition entity."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(
        self, hass: HomeAssistant, entry: OpenAIConfigEntry, subentry: ConfigSubentry
    ) -> None:
        """Initialize the model and its connection settings."""
        self._hass = hass
        self._entry = entry
        self._model = subentry.data.get(CONF_CHAT_MODEL, DEFAULT_ELEVENLABS_STT_MODEL)
        self._transcription_options = subentry.data
        self._attr_unique_id = subentry.subentry_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, subentry.subentry_id)},
            name=subentry.title,
            manufacturer="ElevenLabs",
            model=self._model,
            entry_type=DeviceEntryType.SERVICE,
        )

    def _elevenlabs_key(self) -> str | None:
        """Look up the key on the selected connection."""
        try:
            entry = resolve_provider_entry(
                self._hass, self._entry, self._transcription_options, "model",
                require_loaded=False,
            )
        except HomeAssistantError:
            return None
        return entry.data.get(CONF_ELEVENLABS_API_KEY)

    @property
    @override
    def available(self) -> bool:
        """Report whether the selected connection has an ElevenLabs key."""
        return bool(self._elevenlabs_key())

    @property
    @override
    def supported_languages(self) -> list[str]:
        """Return the languages recognized by Scribe."""
        return _ELEVENLABS_LANGUAGES

    @override
    async def async_process_audio_stream(
        self, metadata: stt.SpeechMetadata, stream: AsyncIterable[bytes]
    ) -> stt.SpeechResult:
        return await async_transcribe_with_speaker(
            self._hass, self._transcription_options, metadata, stream, self._async_transcribe_stream,
            profile=(self._entry.entry_id, self._attr_unique_id),
        )

    async def _async_transcribe_stream(
        self, metadata: stt.SpeechMetadata, stream: AsyncIterable[bytes]
    ) -> stt.SpeechResult:
        """Transcribe the incoming audio with ElevenLabs."""
        if not (key := self._elevenlabs_key()):
            return stt.SpeechResult(None, stt.SpeechResultState.ERROR)

        audio = await _async_read_audio(stream)
        if not audio:
            return stt.SpeechResult(None, stt.SpeechResultState.ERROR)
        if metadata.format == stt.AudioFormats.WAV and not (
            audio.startswith(b"RIFF") and audio[8:12] == b"WAVE"
        ):
            audio = _add_wav_header(audio, metadata)

        extension = metadata.format.value
        languages = _transcription_languages(
            self._transcription_options, metadata.language
        )
        try:
            text = await ElevenLabsClient(self._hass, key).transcribe(
                audio,
                filename=f"audio.{extension}",
                content_type=f"audio/{extension}",
                model_id=self._model,
                language_code=languages[0] if languages else None,
                secondary_language_code=(
                    languages[1]
                    if self._model == SCRIBE_V3_MODEL and len(languages) > 1
                    else None
                ),
            )
        except httpx.HTTPStatusError as exc:
            _LOGGER.warning(
                "ElevenLabs transcription failed (HTTP %s)", exc.response.status_code
            )
        except (httpx.HTTPError, ValueError):
            _LOGGER.warning("Could not transcribe audio with ElevenLabs")
        else:
            return stt.SpeechResult(text, stt.SpeechResultState.SUCCESS)

        return stt.SpeechResult(None, stt.SpeechResultState.ERROR)
