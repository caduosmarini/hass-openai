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


async def _request(
    hass: HomeAssistant,
    options: Mapping[str, Any],
    method: str,
    path: str,
    *,
    audio: bytes | None = None,
    name: str | None = None,
) -> Any:
    try:
        endpoint = URL(options.get(CONF_SPEAKER_ID_URL, ""))
    except (ValueError, TypeError) as err:
        raise ValueError("Configure a URL do identificador no perfil de transcrição.") from err
    if (
        endpoint.scheme not in {"http", "https"} or not endpoint.host
        or endpoint.user is not None or endpoint.query_string or endpoint.fragment
        or not endpoint.path.endswith("/api/identify")
    ):
        raise ValueError("Configure a URL do identificador terminada em /api/identify.")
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
            if response.status == 400 and audio is not None:
                raise ValueError("O identificador recusou a amostra. Grave um trecho mais longo e nítido.")
            if not 200 <= response.status < 300:
                raise ValueError("O identificador rejeitou a operação.")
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
        {"id": row["id"], "name": row["name"], "samples": row.get("samples", 0)}
        for row in data
        if isinstance(row, dict)
        and isinstance(row.get("id"), str) and _ID.fullmatch(row["id"])
        and isinstance(row.get("name"), str)
    ]


async def async_enroll_voice(
    hass: HomeAssistant, options: Mapping[str, Any], name: str, audio: bytes,
) -> str:
    """Create or find a person, add the WAV, and return the person's ID."""
    name = " ".join(name.split())
    if not name or len(name) > 80 or not name.isprintable():
        raise ValueError("Informe um nome válido com até 80 caracteres.")
    lock = hass.data.setdefault("hass_openai_speaker_enrollment_lock", asyncio.Lock())
    async with lock:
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

