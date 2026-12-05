"""Apply configured overrides to an Echo's OpenAI Realtime session."""

from collections.abc import Mapping
import re
from typing import Any

from .const import (
    CONF_CHAT_MODEL,
    CONF_REASONING_EFFORT,
    CONF_RELAY_NOISE_REDUCTION,
    CONF_RELAY_SPEED,
    CONF_RELAY_TRANSCRIPTION_KEYWORDS,
    CONF_RELAY_TRANSCRIPTION_LANGUAGE,
    CONF_RELAY_TRANSCRIPTION_MODEL,
    CONF_RELAY_VOICE,
    REALTIME_RELAY_INHERIT,
    REALTIME_RELAY_NOISE_MODES,
    REALTIME_RELAY_REASONING_LEVELS,
)

_REALTIME_MODEL = re.compile(r"gpt-realtime(?:-[a-z0-9][a-z0-9.-]{0,63})?")
_REALTIME_REASONING_MODEL = re.compile(
    r"gpt-realtime-(?:2|2\.1(?:-mini)?)(?:-[0-9]{4}-[0-9]{2}-[0-9]{2})?"
)
_TRANSCRIPTION_KEYWORD_MODELS = {"gpt-transcribe", "gpt-live-transcribe"}


def is_realtime_model(model: str) -> bool:
    """Return whether the model can be used for Realtime voice sessions."""
    return bool(_REALTIME_MODEL.fullmatch(model)) and not (
        model == "gpt-realtime-whisper" or model.startswith("gpt-realtime-whisper-")
    )


def realtime_transcription_language(value: str) -> str | None:
    """Return a two-letter language code for a locale supported by the API."""
    code = value.strip().replace("_", "-").partition("-")[0]
    return code.lower() if re.fullmatch(r"[A-Za-z]{2}", code) else None


def _explicit_string(value: object) -> str:
    """Read a nonempty string that replaces the Echo's setting."""
    value = value.strip() if isinstance(value, str) else ""
    return "" if value == REALTIME_RELAY_INHERIT else value


def _patch(target: dict[str, Any], updates: dict[str, Any]) -> bool:
    """Apply changed fields, treating an explicit null differently from omission."""
    changed = any(
        key not in target or target[key] != value for key, value in updates.items()
    )
    if changed:
        target.update(updates)
    return changed


def _apply_audio_input(audio_input: dict[str, Any], options: Mapping[str, Any]) -> bool:
    """Apply input-only overrides while preserving formatter and VAD fields."""
    updates: dict[str, Any] = {}
    noise = options.get(CONF_RELAY_NOISE_REDUCTION)
    if isinstance(noise, str) and noise in REALTIME_RELAY_NOISE_MODES:
        existing_noise = audio_input.get("noise_reduction")
        noise_options = existing_noise.copy() if isinstance(existing_noise, dict) else {}
        updates["noise_reduction"] = (
            None if noise == "off" else noise_options | {"type": noise}
        )

    explicit_model = _explicit_string(options.get(CONF_RELAY_TRANSCRIPTION_MODEL))
    transcription = audio_input.get("transcription")
    if transcription is None and explicit_model:
        transcription = {}
    if isinstance(transcription, dict):
        transcription = transcription.copy()
        transcription_options: dict[str, Any] = {}
        if explicit_model:
            transcription_options["model"] = explicit_model
            if explicit_model not in _TRANSCRIPTION_KEYWORD_MODELS:
                transcription.pop("keywords", None)
                transcription.pop("languages", None)
            if explicit_model in ("gpt-realtime-whisper", "gpt-4o-transcribe-diarize"):
                transcription.pop("prompt", None)
            if explicit_model != "gpt-realtime-whisper":
                transcription.pop("delay", None)
        if language := realtime_transcription_language(
            _explicit_string(options.get(CONF_RELAY_TRANSCRIPTION_LANGUAGE))
        ):
            transcription.pop("languages", None)
            transcription_options["language"] = language
        model = explicit_model or transcription.get("model")
        if isinstance(model, str) and model in _TRANSCRIPTION_KEYWORD_MODELS:
            keywords = _explicit_string(options.get(CONF_RELAY_TRANSCRIPTION_KEYWORDS))
            if words := [word for line in keywords.splitlines() if (word := line.strip())]:
                transcription_options["keywords"] = words
        if transcription_options:
            updates["transcription"] = transcription | transcription_options

    return _patch(audio_input, updates)


def apply_realtime_session_options(
    session: dict[str, Any], options: Mapping[str, Any], model: str
) -> bool:
    """Apply explicit session settings and report whether the payload changed."""
    changed = False
    configured_model = _explicit_string(options.get(CONF_CHAT_MODEL))
    if configured_model and configured_model == model and "model" in session:
        # Model selection is negotiated when opening the upstream socket.
        del session["model"]
        changed = True

    reasoning = session.get("reasoning", {})
    effort = options.get(CONF_REASONING_EFFORT)
    if (
        isinstance(reasoning, dict)
        and isinstance(effort, str)
        and effort != REALTIME_RELAY_INHERIT
        and effort in REALTIME_RELAY_REASONING_LEVELS
        and _REALTIME_REASONING_MODEL.fullmatch(model)
        and _patch(reasoning, {"effort": effort})
    ):
        session["reasoning"] = reasoning
        changed = True

    audio = session.get("audio", {})
    if not isinstance(audio, dict):
        return changed

    audio_input = audio.get("input", {})
    if isinstance(audio_input, dict) and _apply_audio_input(audio_input, options):
        audio["input"] = audio_input
        session["audio"] = audio
        changed = True

    audio_output = audio.get("output", {})
    if isinstance(audio_output, dict):
        output_updates: dict[str, Any] = {}
        if voice := _explicit_string(options.get(CONF_RELAY_VOICE)):
            output_updates["voice"] = voice
        speed = options.get(CONF_RELAY_SPEED)
        if type(speed) in (int, float) and 0.25 <= speed <= 1.5:
            output_updates["speed"] = speed
        if _patch(audio_output, output_updates):
            audio["output"] = audio_output
            session["audio"] = audio
            changed = True

    return changed
