"""Instructions scoped to the device that opened a conversation."""

from collections.abc import Mapping
from typing import Any

from homeassistant.components.conversation.const import DOMAIN as ASSISTANT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar, device_registry as dr, llm, template

from .const import (
    CONF_AREA_INSTRUCTIONS,
    CONF_DEVICE_INSTRUCTIONS,
    CONF_ORIGIN_RULES,
    CONF_ORIGIN_TARGET,
    CONF_ORIGIN_TEXT,
    DOMAIN,
)


@callback
def async_conversation_instructions(
    hass: HomeAssistant,
    prompt: str | None,
    *,
    llm_context: llm.LLMContext | None = None,
    user_name: str | None = None,
    decisions: Mapping[str, str | float | None] | None = None,
) -> str:
    """Render the conversation prompt for a turn or for a setup preview."""
    if llm_context is None:
        llm_context = llm.LLMContext(
            platform=DOMAIN,
            context=None,
            language=hass.config.language,
            assistant=ASSISTANT,
            device_id=None,
        )
    return template.Template(prompt or llm.DEFAULT_INSTRUCTIONS_PROMPT, hass).async_render(
        {
            "ha_name": hass.config.location_name,
            "user_name": user_name,
            "llm_context": llm_context,
            "decisao": decisions if decisions is not None else {},
        },
        parse_result=False,
    )


@callback
def async_origin_area_id(hass: HomeAssistant, device_id: str | None) -> str | None:
    """Look up the effective area of the device that sent the request."""
    if device_id and (device := dr.async_get(hass).async_get(device_id)):
        return dr.async_get_effective_area_id(hass, device)
    return None


@callback
def async_origin_area_name(hass: HomeAssistant, device_id: str | None) -> str | None:
    """Return the room name for shortcut classification."""
    if area_id := async_origin_area_id(hass, device_id):
        area = ar.async_get(hass).async_get_area(area_id)
        return area.name if area else area_id
    return None


@callback
def async_origin_instructions(
    hass: HomeAssistant,
    options: Mapping[str, Any],
    device_id: str | None,
    *,
    area_id: str | None = None,
) -> str:
    """Return matching area instructions followed by device instructions."""
    if not device_id and not area_id:
        return ""

    area_rules = options.get(CONF_AREA_INSTRUCTIONS, {}).get(CONF_ORIGIN_RULES, [])
    device_rules = options.get(CONF_DEVICE_INSTRUCTIONS, {}).get(
        CONF_ORIGIN_RULES, []
    )
    if area_rules and area_id is None:
        area_id = async_origin_area_id(hass, device_id)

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
