"""Build and estimate the text sent at the start of a Realtime relay session."""

from collections.abc import Mapping
from dataclasses import dataclass
import json
from types import SimpleNamespace
from typing import Any, Self

from homeassistant.const import CONF_DEVICE_ID, CONF_PROMPT
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import TemplateError
from homeassistant.helpers import template
from homeassistant.util.hass_dict import HassKey

from .assist_snapshot import AssistSnapshot, InventoryLimit, async_assist_snapshot_info
from .const import (
    CONF_PRELOAD_ASSIST_ENTITIES,
    CONF_VERBOSITY,
    LOGGER,
    REALTIME_RELAY_VERBOSITY_INSTRUCTIONS,
)
from .instructions import async_origin_instructions


@dataclass(frozen=True, slots=True)
class RelayContext:
    """The relay's rendered instructions and optional Assist inventory."""

    instructions: str
    assist_inventory: str
    inventory_limit: InventoryLimit | None = None

    @property
    def text(self) -> str:
        """Return the combined session instructions added by the relay."""
        return "\n\n".join(filter(None, (self.instructions, self.assist_inventory)))


@dataclass(frozen=True, slots=True)
class EchoContextEstimate:
    """Only the estimated sizes of the instructions and tools sent by the Echo."""

    instructions: int
    tools: int

    @classmethod
    def from_session(cls, session: Mapping[str, Any]) -> Self:
        """Estimate the Echo's own context before any relay additions."""
        instructions = session.get("instructions")
        tools = session.get("tools")
        tool_text = (
            json.dumps(tools, ensure_ascii=False, separators=(",", ":"))
            if isinstance(tools, list) and tools
            else ""
        )
        return cls(
            estimate_text_tokens(instructions) if isinstance(instructions, str) else 0,
            estimate_text_tokens(tool_text),
        )


DATA_ECHO_CONTEXT_ESTIMATES: HassKey[dict[str, EchoContextEstimate]] = HassKey(
    "hass_openai_relay_echo_context_estimates"
)


def estimate_text_tokens(text: str) -> int:
    """Approximate text tokens without sending the text or loading a tokenizer."""
    return (len(text) + 3) // 4


@callback
def async_relay_context(
    hass: HomeAssistant, options: Mapping[str, Any], *, relay_id: str | None = None
) -> RelayContext:
    """Render the same context for a running relay and its configuration preview."""
    device_id = options.get(CONF_DEVICE_ID)
    general = options.get(CONF_PROMPT, "")
    if general:
        try:
            general = template.Template(general, hass).async_render(
                {
                    "ha_name": hass.config.location_name,
                    "llm_context": SimpleNamespace(device_id=device_id),
                },
                parse_result=False,
            )
        except TemplateError:
            if relay_id is not None:
                LOGGER.warning(
                    "Could not render Realtime instructions for relay %s", relay_id
                )
            general = ""

    verbosity = REALTIME_RELAY_VERBOSITY_INSTRUCTIONS.get(options.get(CONF_VERBOSITY), "")
    origin = async_origin_instructions(hass, options, device_id)
    instructions = "\n\n".join(
        filter(None, (general.strip(), verbosity, origin))
    )
    inventory = (
        async_assist_snapshot_info(hass)
        if options.get(CONF_PRELOAD_ASSIST_ENTITIES, False)
        else AssistSnapshot()
    )
    return RelayContext(instructions, inventory.text, inventory.limit)
