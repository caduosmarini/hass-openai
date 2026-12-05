"""Instructions scoped to the device that opened a conversation."""

from collections.abc import Mapping
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr

from .const import (
    CONF_AREA_INSTRUCTIONS,
    CONF_DEVICE_INSTRUCTIONS,
    CONF_ORIGIN_RULES,
    CONF_ORIGIN_TARGET,
    CONF_ORIGIN_TEXT,
)


@callback
def async_origin_instructions(
    hass: HomeAssistant, options: Mapping[str, Any], device_id: str | None
) -> str:
    """Return matching area instructions followed by device instructions."""
    if not device_id:
        return ""

    area_rules = options.get(CONF_AREA_INSTRUCTIONS, {}).get(CONF_ORIGIN_RULES, [])
    device_rules = options.get(CONF_DEVICE_INSTRUCTIONS, {}).get(
        CONF_ORIGIN_RULES, []
    )
    area_id = None
    if area_rules and (device := dr.async_get(hass).async_get(device_id)):
        area_id = dr.async_get_effective_area_id(hass, device)

    area_instructions = [
        rule[CONF_ORIGIN_TEXT].strip()
        for rule in area_rules
        if area_id and rule[CONF_ORIGIN_TARGET] == area_id
    ]
    device_instructions = [
        rule[CONF_ORIGIN_TEXT].strip()
        for rule in device_rules
        if rule[CONF_ORIGIN_TARGET] == device_id
    ]
    return "\n\n".join(filter(None, (*area_instructions, *device_instructions)))
