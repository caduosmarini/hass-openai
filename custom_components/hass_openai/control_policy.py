"""Deterministic device control permissions for conversation origins."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math

import probatio

from homeassistant.auth.models import User
from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components.conversation.const import DOMAIN as ASSISTANT
from homeassistant.components.homeassistant.exposed_entities import DATA_EXPOSED_ENTITIES
from homeassistant.const import ATTR_DEVICE_CLASS, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State, valid_entity_id
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er, intent, llm

from .const import CONF_ORIGIN_CONTROL_POLICY, DOMAIN
from .instructions import async_origin_area_id
from .speaker_recognition import SpeakerRecognition


_DENIED = "This target or operation is not permitted for this voice device."
_OPAQUE_PLATFORMS = {"command_line", "template", "switch_as_x", "universal"}
_LIST_LIMIT = 80
_VOICE_EXTRA_DOMAINS = frozenset({"light", "climate", "fan", "humidifier", "media_player"})
_VOICE_EXTRA_COVER_CLASSES = frozenset({"awning", "blind", "curtain", "shade", "shutter"})
SPEAKER_EXCEPTIONS = "speaker_exceptions"


@dataclass(frozen=True, slots=True)
class Operation:
    """Fixed service and optional validated numeric argument."""

    service: str
    field: str | None = None
    bounds: tuple[float, float] = (0, 100)
    integer: bool = False


_OPERATIONS = {
    "climate": {
        "turn_on": Operation("turn_on"),
        "turn_off": Operation("turn_off"),
        "set_temperature": Operation("set_temperature", "temperature"),
    },
    "cover": {
        "open": Operation("open_cover"),
        "close": Operation("close_cover"),
        "stop": Operation("stop_cover"),
        "set_position": Operation("set_cover_position", "position", integer=True),
    },
    "fan": {
        "turn_on": Operation("turn_on"),
        "turn_off": Operation("turn_off"),
        "set_speed": Operation("set_percentage", "percentage", integer=True),
    },
    "humidifier": {
        "turn_on": Operation("turn_on"),
        "turn_off": Operation("turn_off"),
        "set_humidity": Operation("set_humidity", "humidity", integer=True),
    },
    "light": {
        "turn_on": Operation("turn_on"),
        "turn_off": Operation("turn_off"),
        "set_brightness": Operation("turn_on", "brightness_pct", integer=True),
    },
    "media_player": {
        "set_volume": Operation("volume_set", "volume_level", (0, 1)),
        "pause": Operation("media_pause"),
        "resume": Operation("media_play"),
        "stop": Operation("media_stop"),
        "next_track": Operation("media_next_track"),
        "previous_track": Operation("media_previous_track"),
    },
    "switch": {
        "turn_on": Operation("turn_on"),
        "turn_off": Operation("turn_off"),
    },
}


@dataclass(frozen=True, slots=True)
class TargetRule:
    """A matching origin rule with immutable destination selectors."""

    mode: str
    entities: frozenset[str]
    devices: frozenset[str]
    areas: frozenset[str]
    speaker_extras: tuple[TargetRule, ...] = ()

    def matches(self, entity_id: str, device_id: str | None, area_id: str | None) -> bool:
        return entity_id in self.entities or device_id in self.devices or area_id in self.areas


@dataclass(frozen=True, slots=True)
class OriginControlPolicy:
    """An intersection of matching allow rules with deny rules taking priority."""

    rules: tuple[TargetRule, ...]
    speaker_rule_names: tuple[str, ...] = ()

    @classmethod
    def for_origin(
        cls, hass: HomeAssistant, options: Mapping, device_id: str | None,
        speaker: SpeakerRecognition | None = None,
    ) -> OriginControlPolicy | None:
        """Look up restrictions using the actual conversation device ID."""
        data = options.get(CONF_ORIGIN_CONTROL_POLICY, {})
        if not data.get("enabled", False) or not device_id:
            return None
        area_id = async_origin_area_id(hass, device_id)
        rules = []
        speaker_rule_names = []
        for row in data.get("rules", ()):
            if device_id not in row.get("source_devices", ()) and (
                not area_id or area_id not in row.get("source_areas", ())
            ):
                continue
            extras = ()
            if row["mode"] == "allow" and speaker and speaker.speaker_id and speaker.speaker_source:
                extras = tuple(
                    TargetRule(
                        "allow",
                        frozenset(extra.get("entities", ())),
                        frozenset(extra.get("devices", ())),
                        frozenset(extra.get("areas", ())),
                    )
                    for extra in row.get(SPEAKER_EXCEPTIONS, ())
                    if extra.get("speaker_id") == speaker.speaker_id
                    and extra.get("speaker_source") == speaker.speaker_source
                    and (extra.get("entities") or extra.get("devices") or extra.get("areas"))
                )
                if extras and (name := row.get("name")):
                    speaker_rule_names.append(name)
            rules.append(TargetRule(
                row["mode"],
                frozenset(row.get("entities", ())),
                frozenset(row.get("devices", ())),
                frozenset(row.get("areas", ())),
                extras,
            ))
        return cls(tuple(rules), tuple(speaker_rule_names)) if rules else None

    def _target(self, hass: HomeAssistant, entity_id: str) -> tuple[State, er.RegistryEntry]:
        registry = er.async_get(hass)
        entry = registry.async_get(entity_id)
        state = hass.states.get(entity_id)
        if not entry or not state or entry.disabled or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            raise HomeAssistantError(_DENIED)
        area_id = entry.area_id or async_origin_area_id(hass, entry.device_id)
        supports_voice_extra = state.domain in _VOICE_EXTRA_DOMAINS or (
            state.domain == "cover"
            and state.attributes.get(ATTR_DEVICE_CLASS) in _VOICE_EXTRA_COVER_CLASSES
        )
        for rule in self.rules:
            matched = rule.matches(entity_id, entry.device_id, area_id)
            if not matched and supports_voice_extra and rule.mode == "allow":
                matched = any(
                    extra.matches(entity_id, entry.device_id, area_id)
                    for extra in rule.speaker_extras
                )
            if matched != (rule.mode == "allow"):
                raise HomeAssistantError(_DENIED)
        return state, entry

    def direct_targets(self, hass: HomeAssistant, entity_id: str) -> tuple[str, ...]:
        """Resolve a direct target or every member of a supported native group."""
        if not valid_entity_id(entity_id):
            raise HomeAssistantError(_DENIED)
        return tuple(dict.fromkeys(self._expand_targets(hass, entity_id, frozenset())))

    def _expand_targets(
        self, hass: HomeAssistant, entity_id: str, ancestors: frozenset[str]
    ) -> tuple[str, ...]:
        state, entry = self._target(hass, entity_id)
        domain = state.domain
        if (
            domain not in _OPERATIONS
            or entity_id in ancestors
            or len(ancestors) >= 16
            or entry.platform in _OPAQUE_PLATFORMS
            or entry.entity_category is not None
        ):
            raise HomeAssistantError(_DENIED)
        members = state.attributes.get("entity_id")
        if entry.platform == "group":
            if not isinstance(members, (list, tuple)) or not members:
                raise HomeAssistantError(_DENIED)
            leaves = []
            for member in members:
                if not isinstance(member, str) or not member.startswith(f"{domain}."):
                    raise HomeAssistantError(_DENIED)
                leaves.extend(self._expand_targets(hass, member, ancestors | {entity_id}))
            return tuple(leaves)
        device = dr.async_get(hass).async_get(entry.device_id) if entry.device_id else None
        if device and (device.model or "").casefold() == "group":
            # For example, Zigbee2MQTT exports its multicast groups as MQTT devices.
            raise HomeAssistantError(_DENIED)
        if members or (
            domain == "media_player"
            and (
                entry.platform == "music_assistant"
                or state.attributes.get("mass_player_type") == "group"
                or set(state.attributes.get("group_members") or ()) - {entity_id}
            )
        ):
            raise HomeAssistantError(_DENIED)
        return (entity_id,)

    def allows_direct(self, hass: HomeAssistant, entity_id: str) -> bool:
        """Check an action that will be dispatched directly to one entity."""
        try:
            return self.direct_targets(hass, entity_id) == (entity_id,)
        except HomeAssistantError:
            return False


def control_denied_response(language: str) -> intent.IntentResponse:
    """Refuse a blocked shortcut without falling back to unrestricted execution."""
    response = intent.IntentResponse(language)
    portuguese = language.lower().replace("_", "-").split("-")[0] == "pt"
    response.async_set_error(
        intent.IntentResponseErrorCode.FAILED_TO_HANDLE,
        "Este aparelho de voz não tem permissão para executar essa ação."
        if portuguese else _DENIED,
    )
    return response


async def _user(hass: HomeAssistant, context: llm.LLMContext) -> User | None:
    user_id = context.context.user_id if context.context else None
    if user_id is None:
        return None
    user = await hass.auth.async_get_user(user_id)
    if user is None or not user.is_active:
        raise HomeAssistantError(_DENIED)
    return user


def _exposed(hass: HomeAssistant, entity_id: str) -> bool:
    exposed = hass.data.get(DATA_EXPOSED_ENTITIES)
    return bool(exposed and exposed.async_get_should_expose(ASSISTANT, entity_id))


class ListPermittedTargets(llm.Tool):
    """Resolve natural names against the permitted, exposed inventory."""

    integration = DOMAIN
    name = "ListPermittedTargets"
    description = "List permitted devices by name, area or domain. Use their exact entity IDs with ControlPermittedTarget."
    parameters = probatio.Schema({probatio.Optional("search"): str})

    def __init__(self, policy: OriginControlPolicy) -> None:
        self.policy = policy

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        search = self.parameters(tool_input.tool_args).get("search", "").strip().casefold()
        user = await _user(hass, llm_context)
        registry = er.async_get(hass)
        areas = ar.async_get(hass)
        entities = []
        for state in hass.states.async_all(_OPERATIONS):
            entity_id = state.entity_id
            if not _exposed(hass, entity_id):
                continue
            entry = registry.async_get(entity_id)
            if entry is None:
                continue
            area_id = entry.area_id or async_origin_area_id(hass, entry.device_id)
            area = areas.async_get_area(area_id) if area_id else None
            area_name = area.name if area else ""
            aliases = sorted(alias for alias in entry.aliases if isinstance(alias, str))
            if search and not all(
                word in f"{entity_id} {state.name} {area_name} {' '.join(aliases)}".casefold()
                for word in search.split()
            ):
                continue
            try:
                targets = self.policy.direct_targets(hass, entity_id)
            except HomeAssistantError:
                continue
            if not all(
                _exposed(hass, target)
                and (user is None or user.permissions.check_entity(target, POLICY_CONTROL))
                for target in (entity_id, *targets)
            ):
                continue
            if len(entities) == _LIST_LIMIT:
                return llm.ToolResult(data={"entities": entities, "truncated": True})
            item = {
                "entity_id": entity_id,
                "name": state.name,
                "area": area_name,
                "aliases": aliases,
                "operations": list(_OPERATIONS[state.domain]),
            }
            if user is None or user.permissions.check_entity(entity_id, POLICY_READ):
                item["state"] = state.state
            entities.append(item)
        return llm.ToolResult(data={"entities": entities})


class ControlPermittedTarget(llm.Tool):
    """Run a bounded action with no caller-supplied service or target expansion."""

    integration = DOMAIN
    name = "ControlPermittedTarget"
    description = (
        "Control one exact entity ID from ListPermittedTargets. For a numeric operation "
        "pass value (brightness, humidity, position and speed in percent, volume from "
        "0 to 1, temperature in the Home Assistant temperature unit)."
    )
    parameters = probatio.Schema(
        {
            probatio.Required("entity_id"): str,
            probatio.Required("operation"): str,
            probatio.Optional("value"): probatio.Any(int, float),
        }
    )

    def __init__(self, policy: OriginControlPolicy) -> None:
        self.policy = policy

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        args = self.parameters(tool_input.tool_args)
        entity_id = args["entity_id"]
        user = await _user(hass, llm_context)
        targets = self.policy.direct_targets(hass, entity_id)
        if not all(
            _exposed(hass, target)
            and (user is None or user.permissions.check_entity(target, POLICY_CONTROL))
            for target in (entity_id, *targets)
        ):
            raise HomeAssistantError(_DENIED)

        domain = entity_id.partition(".")[0]
        operation = _OPERATIONS[domain].get(args["operation"])
        if operation is None or not hass.services.has_service(domain, operation.service):
            raise HomeAssistantError(_DENIED)
        value = args.get("value")
        data = {"entity_id": list(targets)}
        if operation.field:
            minimum, maximum = operation.bounds
            if operation.field == "temperature":
                limits = [
                    (state.attributes.get("min_temp"), state.attributes.get("max_temp"))
                    for target in targets
                    if (state := hass.states.get(target)) is not None
                ]
                if len(limits) != len(targets) or any(
                    type(low) not in (int, float) or type(high) not in (int, float)
                    for low, high in limits
                ):
                    raise HomeAssistantError(_DENIED)
                minimum = max(low for low, _ in limits)
                maximum = min(high for _, high in limits)
            if (
                type(value) not in (int, float)
                or not minimum <= value <= maximum
                or not math.isfinite(value)
                or (operation.integer and int(value) != value)
            ):
                raise HomeAssistantError("The value is outside the permitted range.")
            data[operation.field] = int(value) if operation.integer else value
        elif value is not None:
            raise HomeAssistantError("This operation does not take a value.")

        await hass.services.async_call(
            domain, operation.service, data, blocking=True, context=llm_context.context
        )
        return llm.ToolResult(data={"entity_id": entity_id, "operation": args["operation"]})


class ScopedControlAPI(llm.API):
    """Use only guarded tools for restricted conversation turns."""

    def __init__(self, hass: HomeAssistant, policy: OriginControlPolicy, control: bool) -> None:
        super().__init__(hass=hass, id=f"{DOMAIN}_scoped_control", name="Origin control policy")
        self.policy = policy
        self.control = control

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        tools = [ListPermittedTargets(self.policy), ControlPermittedTarget(self.policy)] if self.control else []
        return llm.APIInstance(
            api=self,
            api_prompt=(
                "This voice device has restricted access. Use only the permitted entity IDs "
                "and operations returned by ListPermittedTargets. Never claim an action ran "
                "unless its tool completed. If it is blocked, explain the restriction."
            ),
            llm_context=llm_context,
            tools=tools,
        )
