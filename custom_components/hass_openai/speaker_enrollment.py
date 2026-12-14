"""Enrollment through the speaker service configured on a transcription profile."""

import asyncio
from base64 import b64decode
from binascii import Error as Base64Error
from collections.abc import Mapping
from io import BytesIO
import re
from typing import Any
from uuid import NAMESPACE_URL, uuid5
import wave

from aiohttp import ClientError, ClientTimeout
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from yarl import URL

from .const import CONF_SPEAKER_ID_TOKEN, CONF_SPEAKER_ID_URL

MAX_SAMPLE_BYTES = 8 * 32000 + 44
MAX_SAMPLE_BASE64 = 4 * ((MAX_SAMPLE_BYTES + 2) // 3)
_MAX_PLAYBACK_BYTES = 10 * 1024 * 1024
_ID = re.compile(r"[a-zA-Z0-9_-]{1,100}")
_TIMEOUT = ClientTimeout(total=15)


def decode_sample(encoded: str) -> bytes:
    """Validate the bounded mono WAV emitted by the panel."""
    if len(encoded) > MAX_SAMPLE_BASE64:
        raise ValueError("A gravação deve ter até 8 segundos.")
    try:
        audio = b64decode(encoded, validate=True)
        with wave.open(BytesIO(audio), "rb") as wav:
            frames = wav.getnframes()
            if (
                wav.getnchannels() != 1
                or wav.getsampwidth() != 2
                or wav.getframerate() != 16000
                or not 16000 <= frames <= 8 * 16000
                or len(wav.readframes(frames)) != frames * 2
            ):
                raise ValueError
    except (Base64Error, EOFError, ValueError, wave.Error) as err:
        raise ValueError("Grave de 1 a 8 segundos de áudio.") from err
    return audio


def speaker_endpoint(value: Any) -> URL:
    """Validate and normalize the configured identification URL."""
    try:
        endpoint = URL(value)
        host = endpoint.host
    except (ValueError, TypeError) as err:
        raise ValueError("Configure a URL do identificador no perfil de transcrição.") from err
    if (
        endpoint.scheme not in {"http", "https"} or not host
        or endpoint.user is not None or endpoint.query_string or endpoint.fragment
        or not endpoint.path.endswith("/api/identify")
    ):
        raise ValueError("Configure a URL do identificador terminada em /api/identify.")
    return endpoint


def speaker_enrollment_lock(hass: HomeAssistant) -> asyncio.Lock:
    """Serialize changes to enrollment and its private playback copies."""
    return hass.data.setdefault("hass_openai_speaker_enrollment_lock", asyncio.Lock())


async def _request(
    hass: HomeAssistant,
    options: Mapping[str, Any],
    method: str,
    path: str,
    *,
    audio: bytes | None = None,
    name: str | None = None,
    allow_missing: bool = False,
    read_wav: bool = False,
) -> Any:
    endpoint = speaker_endpoint(options.get(CONF_SPEAKER_ID_URL, ""))
    endpoint = endpoint.with_path(endpoint.path.removesuffix("/identify") + "/" + path)
    headers = {}
    if token := options.get(CONF_SPEAKER_ID_TOKEN):
        headers["Authorization"] = f"Bearer {token}"
    if audio is not None:
        headers["Content-Type"] = "audio/wav"
    try:
        async with async_get_clientsession(hass).request(
            method, endpoint, headers=headers, data=audio,
            json={"name": name} if name is not None else None,
            allow_redirects=False, timeout=_TIMEOUT,
        ) as response:
            if response.status in {401, 403}:
                raise ValueError("Confira o token do identificador no perfil de transcrição.")
            if allow_missing and response.status in {404, 405, 501}:
                return None
            if read_wav and response.status == 404:
                raise ValueError("Esta amostra está sem áudio no identificador.")
            if response.status == 400 and audio is not None:
                raise ValueError("O identificador recusou a amostra. Grave um trecho mais longo e nítido.")
            if not 200 <= response.status < 300:
                raise ValueError("O identificador rejeitou a operação.")
            if read_wav:
                if response.content_type not in {"audio/wav", "audio/x-wav", "audio/wave"}:
                    raise ValueError("O identificador não retornou um arquivo WAV.")
                payload = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    if len(payload) + len(chunk) > _MAX_PLAYBACK_BYTES:
                        raise ValueError("O áudio excede o limite de 10 MiB.")
                    payload.extend(chunk)
                try:
                    with wave.open(BytesIO(payload), "rb") as wav:
                        if not wav.getnframes():
                            raise ValueError
                except (EOFError, ValueError, wave.Error) as err:
                    raise ValueError("O identificador não retornou um arquivo WAV.") from err
                return bytes(payload)
            try:
                return await response.json()
            except (ValueError, ClientError) as err:
                raise ValueError("O identificador retornou uma resposta inesperada.") from err
    except (ClientError, TimeoutError) as err:
        raise ValueError("Não consegui conectar ao identificador de voz.") from err


async def async_list_voices(
    hass: HomeAssistant, options: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Read only the public fields of profiles from the configured add-on."""
    data = await _request(hass, options, "GET", "speakers")
    if not isinstance(data, list):
        raise ValueError("O identificador retornou uma lista inválida.")
    return [
        {
            "id": row["id"],
            "name": row["name"],
            "samples": _sample_count(row.get("samples")) or 0,
            "stored_recordings": _sample_count(row.get("recordings")),
        }
        for row in data
        if isinstance(row, dict)
        and isinstance(row.get("id"), str) and _ID.fullmatch(row["id"])
        and isinstance(row.get("name"), str)
    ]


def _sample_count(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


async def async_list_voice_samples(
    hass: HomeAssistant, options: Mapping[str, Any], speaker_id: str,
) -> list[dict[str, Any]] | None:
    """Read sample metadata from an add-on with the playback extension."""
    if not _ID.fullmatch(speaker_id):
        raise ValueError("Identificador de voz inválido.")
    data = await _request(hass, options, "GET", f"speakers/{speaker_id}/samples", allow_missing=True)
    if data is None:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("samples"), list):
        raise ValueError("O identificador retornou uma lista de amostras inválida.")
    samples = {}
    for row in data["samples"]:
        if not isinstance(row, dict) or (index := _sample_count(row.get("index"))) is None:
            raise ValueError("O identificador retornou uma amostra inválida.")
        duration = row.get("speech_seconds")
        samples[index] = {
            "index": index,
            "speech_seconds": (
                duration
                if type(duration) in (int, float) and 0 <= duration < 86400
                else None
            ),
            "has_audio": row.get("has_audio") is True,
        }
    return [samples[index] for index in sorted(samples)]


async def async_get_voice_sample_audio(
    hass: HomeAssistant, options: Mapping[str, Any], speaker_id: str, index: int,
) -> bytes:
    """Read the WAV for one enrolled sample from the configured add-on."""
    if not _ID.fullmatch(speaker_id) or _sample_count(index) is None:
        raise ValueError("Identificador de amostra inválido.")
    return await _request(hass, options, "GET", f"speakers/{speaker_id}/samples/{index}/audio", read_wav=True)


async def async_delete_voice(
    hass: HomeAssistant, options: Mapping[str, Any], speaker_id: str,
    index: int | None = None,
) -> None:
    """Delete an enrolled person or a sample listed by the identifier."""
    if not options.get(CONF_SPEAKER_ID_TOKEN):
        raise ValueError("Configure o token do identificador antes de excluir vozes ou amostras.")
    if not _ID.fullmatch(speaker_id):
        raise ValueError("Identificador de voz inválido.")
    path = f"speakers/{speaker_id}"
    if index is not None:
        if _sample_count(index) is None:
            raise ValueError("Identificador de amostra inválido.")
        samples = await async_list_voice_samples(hass, options, speaker_id)
        if samples is None or not any(sample["index"] == index for sample in samples):
            raise ValueError("Esta amostra não está disponível para exclusão.")
        path += f"/samples/{index}"
    await _request(hass, options, "DELETE", path)


async def async_enroll_voice(
    hass: HomeAssistant, options: Mapping[str, Any], name: str, audio: bytes,
) -> str:
    """Create or find a person, add the WAV, and return the person's ID."""
    name = " ".join(name.split())
    if not name or len(name) > 80 or not name.isprintable():
        raise ValueError("Informe um nome válido com até 80 caracteres.")
    voices = await async_list_voices(hass, options)
    matches = [voice for voice in voices if voice["name"].casefold() == name.casefold()]
    if len(matches) > 1:
        raise ValueError("Há mais de uma voz com esse nome no identificador.")
    if matches:
        speaker_id = matches[0]["id"]
    else:
        speaker_id = uuid5(NAMESPACE_URL, "hass-openai/voice/" + name.casefold()).hex
        await _request(hass, options, "PUT", f"speakers/{speaker_id}", name=name)
    await _request(hass, options, "POST", f"speakers/{speaker_id}/samples", audio=audio)
    return speaker_id

