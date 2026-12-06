"""Bounded diagnostic history for the Conversation agent."""

import asyncio
import json
from collections.abc import Mapping
from time import perf_counter
from typing import Any

from homeassistant.components import ai_task
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, LOGGER

CONF_HISTORY_LIMIT = "history_limit"
MAX_HISTORY_LIMIT = 100
_SAVE_DELAY = 5
_TEXT_LIMIT = 16000
_DECISIONS_DETAIL_LIMIT = 64 * 1024
_DECISIONS_OPTIONS_LIMIT = 64
_DATA_KEY = f"{DOMAIN}_conversation_history"


def history_limit(settings: Mapping[str, Any]) -> int:
    """Read the retention setting, with recording disabled by default."""
    limit = settings.get(CONF_HISTORY_LIMIT, 0)
    return limit if type(limit) is int and 0 <= limit <= MAX_HISTORY_LIMIT else 0


class ConversationTrace:
    """Record the observable stages of one interaction."""

    def __init__(self, request: str, device_id: str | None) -> None:
        self._started = perf_counter()
        self.at = dt_util.utcnow().isoformat()
        self.request = request[:_TEXT_LIMIT]
        self.device_id = device_id
        self.steps: list[dict[str, Any]] = []
        self._decision_detail_remaining = _DECISIONS_DETAIL_LIMIT
        self.step("received")

    def step(self, stage: str, **details: Any) -> None:
        self.steps.append(
            {"stage": stage, "elapsed_ms": round((perf_counter() - self._started) * 1000), **details}
        )

    def decision_call(
        self,
        kind: str,
        status: str,
        questions: Mapping[str, ai_task.EvaluationQuestion],
        answers: Mapping[str, ai_task.EvaluationAnswer],
        minimum: float | None,
        *,
        estimated: bool = False,
    ) -> None:
        """Record a bounded summary of the actual call and its answers."""
        details = []
        for name, question in questions.items():
            answer = answers.get(name)
            row: dict[str, Any] = {
                "name": name[:120],
                "instructions": _excerpt(question["instructions"], 2400),
            }
            if question["type"] == "choice":
                choice = answer.choice if isinstance(answer, ai_task.ChoiceAnswer) else None
                probabilities = answer.probabilities if isinstance(answer, ai_task.ChoiceAnswer) else {}
                criteria = question["criteria"]
                keys = list(criteria)[:_DECISIONS_OPTIONS_LIMIT]
                if choice in criteria and choice not in keys:
                    keys[-1] = choice
                row.update(
                    choice=choice[:120] if choice is not None else None,
                    options=[
                        {
                            "key": key[:120],
                            "selected": key == choice,
                            "description": _excerpt(criteria[key], 300),
                            "probability": probability
                            if (probability := probabilities.get(key)) is not None and 0 <= probability <= 1
                            else None,
                        }
                        for key in keys
                    ],
                    omitted_options=len(criteria) - len(keys),
                )
            elif isinstance(answer, ai_task.NoulAnswer) and 0 <= answer.noul <= 1:
                row["probability"] = answer.noul
            cost = len(json.dumps(row, ensure_ascii=True))
            if cost > self._decision_detail_remaining:
                break
            self._decision_detail_remaining -= cost
            details.append(row)

        self.step(
            "decisions_call", outcome=status, count=len(questions),
            call={
                "kind": kind, "minimum": minimum, "questions": details,
                "estimated": estimated,
                "omitted_questions": len(questions) - len(details),
            },
        )

    def finish(self, status: str, response: str) -> dict[str, Any]:
        self.step("finished", outcome=status)
        return {
            "at": self.at,
            "request": self.request,
            "device_id": self.device_id,
            "response": response[:_TEXT_LIMIT],
            "status": status,
            "duration_ms": self.steps[-1]["elapsed_ms"],
            "steps": self.steps,
        }


def _excerpt(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


class ConversationHistory:
    """Load and prune one agent's local history under a shared lock."""

    def __init__(self, hass: HomeAssistant, entry_id: str, subentry_id: str) -> None:
        self._hass = hass
        self._entry_id = entry_id
        self._subentry_id = subentry_id
        self._store: Store[list[dict[str, Any]]] = Store(
            hass, 1, f"{DOMAIN}.conversation_history.{subentry_id}", private=True
        )
        self._lock = asyncio.Lock()
        self._rows: list[dict[str, Any]] | None = None

    def _limit(self) -> int:
        entry = self._hass.config_entries.async_get_entry(self._entry_id)
        subentry = entry.subentries.get(self._subentry_id) if entry is not None else None
        return history_limit(subentry.data) if subentry is not None else 0

    async def _async_load(self) -> list[dict[str, Any]]:
        if self._rows is None:
            self._rows = await self._store.async_load() or []
        return self._rows

    async def async_append(self, interaction: dict[str, Any]) -> None:
        async with self._lock:
            if not self._limit():
                return
            try:
                rows = await self._async_load()
            except (OSError, ValueError) as err:
                LOGGER.warning("Conversation history load failed (%s)", type(err).__name__)
                return
            if not (limit := self._limit()):
                return
            rows.append(interaction)
            rows.sort(key=lambda item: item["at"], reverse=True)
            del rows[limit:]
            self._store.async_delay_save(lambda: rows, _SAVE_DELAY)

    async def async_read(self) -> dict[str, Any]:
        async with self._lock:
            limit = self._limit()
            rows = await self._async_load() if limit else []
            return {"limit": limit, "interactions": rows[: self._limit()]}

    async def async_prune(self) -> None:
        async with self._lock:
            rows = await self._async_load()
            limit = self._limit()
            if len(rows) > limit:
                del rows[limit:]
                await self._store.async_save(rows)


def async_conversation_history(
    hass: HomeAssistant, entry_id: str, subentry_id: str
) -> ConversationHistory:
    """Reuse the history store across reads, writes, and agent reconfiguration."""
    stores = hass.data.setdefault(_DATA_KEY, {})
    if subentry_id not in stores:
        stores[subentry_id] = ConversationHistory(hass, entry_id, subentry_id)
    return stores[subentry_id]
