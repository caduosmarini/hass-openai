"""Private playback copies of voice samples enrolled through the panel."""

import asyncio
from base64 import b64encode
from hashlib import sha256
import json
from typing import NotRequired, TypedDict
from uuid import uuid4

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .speaker_enrollment import MAX_STORED_RECORDING_BYTES

MAX_RECORDINGS = 40
_ENCODED_AUDIO_BUDGET = 16 * 1024 * 1024
_STORE_KEY = f"{DOMAIN}.speaker_recordings"


class _Recording(TypedDict):
    id: str
    scope: str
    speaker_id: str
    service_scope: NotRequired[str]
    at: str
    audio: str


def recording_scope(entry_id: str, subentry_id: str, endpoint: str) -> str:
    """Bind recordings to an integration entry, STT profile and service."""
    identifiers = json.dumps((entry_id, subentry_id, endpoint), separators=(",", ":"))
    return sha256(identifiers.encode()).hexdigest()


def recording_service_scope(endpoint: str) -> str:
    """Bind new recordings to their server independently of the profile."""
    return sha256(endpoint.encode()).hexdigest()


class SpeakerRecordings:
    """Store bounded enrollment WAVs without involving the speech pipeline."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[list[_Recording]] = Store(
            hass, 1, _STORE_KEY, private=True, atomic_writes=True, serialize_in_event_loop=False
        )
        self._lock = asyncio.Lock()
        self._rows: list[_Recording] | None = None

    async def _async_load(self) -> list[_Recording]:
        if self._rows is None:
            self._rows = await self._store.async_load() or []
        return self._rows

    async def async_add(
        self, scope: str, speaker_id: str, audio: bytes, *, service_scope: str | None = None,
    ) -> bool:
        if not 0 < len(audio) <= MAX_STORED_RECORDING_BYTES:
            return False
        row: _Recording = {
            "id": uuid4().hex,
            "scope": scope,
            "speaker_id": speaker_id,
            "at": dt_util.utcnow().isoformat(),
            "audio": b64encode(audio).decode("ascii"),
        }
        if service_scope is not None:
            row["service_scope"] = service_scope
        async with self._lock:
            rows = await self._async_load()
            updated = [row, *rows[: MAX_RECORDINGS - 1]]
            total_bytes = sum(len(item["audio"]) for item in updated)
            while total_bytes > _ENCODED_AUDIO_BUDGET:
                total_bytes -= len(updated.pop()["audio"])
            await self._store.async_save(updated)
            self._rows = updated
        return True

    async def async_list(self, scope: str) -> dict[str, list[dict[str, str]]]:
        async with self._lock:
            rows = await self._async_load()
            recordings: dict[str, list[dict[str, str]]] = {}
            for row in rows:
                if row["scope"] == scope:
                    recordings.setdefault(row["speaker_id"], []).append(
                        {"id": row["id"], "at": row["at"]}
                    )
            return recordings

    async def async_get(self, scope: str, recording_id: str) -> str | None:
        async with self._lock:
            return next(
                (
                    row["audio"] for row in await self._async_load()
                    if row["scope"] == scope and row["id"] == recording_id
                ),
                None,
            )

    async def async_remove(self, scope: str, recording_id: str) -> bool:
        async with self._lock:
            rows = await self._async_load()
            updated = [
                row for row in rows if row["scope"] != scope or row["id"] != recording_id
            ]
            if len(updated) == len(rows):
                return False
            await self._store.async_save(updated)
            self._rows = updated
            return True

    async def async_remove_voice(
        self, service_scope: str, scopes: set[str], speaker_id: str,
    ) -> None:
        """Remove private copies of a deleted voice on this service."""
        async with self._lock:
            rows = await self._async_load()
            updated = [
                row for row in rows
                if row["speaker_id"] != speaker_id or (
                    row.get("service_scope") != service_scope and row["scope"] not in scopes
                )
            ]
            if len(updated) != len(rows):
                await self._store.async_save(updated)
                self._rows = updated


def async_speaker_recordings(hass: HomeAssistant) -> SpeakerRecordings:
    """Reuse the same store and lock for all enrollment profiles."""
    if _STORE_KEY not in hass.data:
        hass.data[_STORE_KEY] = SpeakerRecordings(hass)
    return hass.data[_STORE_KEY]
