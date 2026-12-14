"""Catalog and execute eligible device actions for Assist."""

from asyncio import Lock
from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from math import isclose, isfinite
from typing import Literal

from homeassistant.auth.models import User
from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components.climate.const import (
    ATTR_HVAC_MODES,
    ATTR_MAX_TEMP,
    ATTR_MIN_TEMP,
    ATTR_TARGET_TEMP_STEP,
    DOMAIN as CLIMATE,
    ClimateEntityFeature,
)
from homeassistant.components.conversation import DOMAIN as ASSISTANT
from homeassistant.components.conversation import ConversationInput
from homeassistant.components.cover.const import (
    ATTR_CURRENT_POSITION,
    ATTR_POSITION,
    DOMAIN as COVER,
    CoverEntityFeature,
)
from homeassistant.components.homeassistant.const import DATA_EXPOSED_ENTITIES
from homeassistant.components.light.const import (
    ATTR_BRIGHTNESS,
    ATTR_BRIGHTNESS_PCT,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_MAX_COLOR_TEMP_KELVIN,
    ATTR_MIN_COLOR_TEMP_KELVIN,
    ATTR_RGB_COLOR,
    ATTR_SUPPORTED_COLOR_MODES,
    COLOR_MODES_BRIGHTNESS,
    COLOR_MODES_COLOR,
    DOMAIN as LIGHT,
    ColorMode,
)
from homeassistant.components.media_player.const import (
    ATTR_MEDIA_VOLUME_LEVEL,
    DOMAIN as MEDIA_PLAYER,
    MediaPlayerEntityFeature,
)
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    ATTR_TEMPERATURE,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar, entity_registry as er, intent, llm

from .action_failure import ActionFailure
from .control_policy import OriginControlPolicy
from .const import LOGGER
from .expanded_controls import (
    CONTROL_DOMAINS,
    ControlParameter,
    control_actions,
    observe_control_action,
    plan_control_action,
)
from .expanded_fan_timer import (
    FAN_TIMER_DOMAINS,
    FanTimerParameter,
    fan_timer_actions,
    fan_timer_speech,
    observe_fan_timer_action,
    plan_fan_timer_action,
    timer_remaining_speech,
)
from .expanded_numbers import quantize_numeric_value, validate_numeric_value
from .expanded_reads import READ_DOMAINS, read_control_actions, read_entity_state
from .instructions import async_origin_area_id

_LOCKS = "hass_openai.expanded_action_locks"
_AVAILABLE = (STATE_UNAVAILABLE, STATE_UNKNOWN)
_WINDOW_COVERINGS = frozenset({"awning", "blind", "curtain", "shade", "shutter"})

_LABELS = {
    "set_temperature": "Definir temperatura",
    "raise_temperature": "Aumentar temperatura por um valor",
    "lower_temperature": "Diminuir temperatura por um valor",
    "turn_on": "Ligar",
    "turn_off": "Desligar",
    "set_hvac_mode": "Definir modo",
    "open_cover": "Abrir por completo",
    "close_cover": "Fechar por completo",
    "stop_cover": "Parar",
    "set_cover_position": "Definir percentual de abertura",
    "set_brightness": "Definir brilho",
    "raise_brightness": "Aumentar brilho por um valor",
    "lower_brightness": "Diminuir brilho por um valor",
    "set_light_kelvin": "Definir temperatura de cor",
    "set_light_color": "Definir cor",
    "set_volume": "Definir volume",
    "raise_volume": "Aumentar volume por um valor",
    "lower_volume": "Diminuir volume por um valor",
    "select_option": "Selecionar opção",
    "set_input_number": "Definir valor",
    "raise_input_number": "Aumentar valor por um incremento",
    "lower_input_number": "Diminuir valor por um incremento",
    "read_state": "Consultar estado",
    "set_fan_percentage": "Definir velocidade em percentual",
    "raise_fan_percentage": "Aumentar velocidade por um valor",
    "lower_fan_percentage": "Diminuir velocidade por um valor",
    "set_fan_oscillation": "Definir oscilação",
    "start_timer": "Iniciar com duração",
    "pause_timer": "Pausar",
    "cancel_timer": "Cancelar",
    "read_timer_remaining": "Consultar tempo restante",
}
_HVAC_LABELS = {
    "off": "desligado",
    "heat": "aquecer",
    "cool": "resfriar",
    "heat_cool": "aquecer e resfriar",
    "auto": "automático",
    "dry": "desumidificar",
    "fan_only": "ventilar",
}

_LIGHT_COLORS = {
    "red": ("vermelho", (255, 0, 0)),
    "green": ("verde", (0, 128, 0)),
    "blue": ("azul", (0, 0, 255)),
    "yellow": ("amarelo", (255, 255, 0)),
    "orange": ("laranja", (255, 165, 0)),
    "purple": ("roxo", (128, 0, 128)),
    "violet": ("violeta", (238, 130, 238)),
    "pink": ("rosa", (255, 192, 203)),
    "magenta": ("magenta", (255, 0, 255)),
    "cyan": ("ciano", (0, 255, 255)),
    "turquoise": ("turquesa", (64, 224, 208)),
    "white": ("branco", (255, 255, 255)),
}

type ExpandedGroup = Literal[
    "climate", "cover", "light", "select", "input_number",
    "switch", "fan", "sensor", "timer", "media_player",
]
type ActionValue = str | int | float | tuple[int, int, int] | None


@dataclass(frozen=True, slots=True)
class ActionParameter:
    """Numeric constraint published to the selector and checked again at execution."""

    unit: str
    minimum: float
    maximum: float
    step: float | None
    mode: Literal["absolute", "relative"] = "absolute"


@dataclass(frozen=True, slots=True)
class ExpandedAction:
    """One supported action for one Assist-exposed entity."""

    id: str
    group: ExpandedGroup
    operation: str
    entity_id: str
    name: str
    area_id: str | None
    area_name: str | None
    aliases: tuple[str, ...] = ()
    area_aliases: tuple[str, ...] = ()
    origin_match: bool = False
    parameter: ActionParameter | None = None
    option: str | None = None
    requires_explicit_control: bool = False
    device_class: str | None = None

    @property
    def read_only(self) -> bool:
        return self.operation in ("read_state", "read_timer_remaining")

    @property
    def choices(self) -> tuple[str, ...]:
        return (self.option,) if self.option is not None else ()

    @property
    def action_label(self) -> str:
        label = _LABELS[self.operation]
        return f"{label}: {option}" if (option := self.option_label) else label

    @property
    def option_label(self) -> str | None:
        if self.option is None:
            return None
        if self.operation == "set_hvac_mode":
            return _HVAC_LABELS[self.option]
        if self.operation == "set_light_color":
            return _LIGHT_COLORS[self.option][0]
        if self.operation == "set_fan_oscillation":
            return "ligada" if self.option == "on" else "desligada"
        return self.option


@dataclass(frozen=True, slots=True)
class ExpandedActionPlan:
    """Validated desired state and exact service dispatch for an action."""

    action: ExpandedAction
    service: str | None
    argument: str | None
    requested_value: ActionValue
    requested_unit: str | None
    applied_value: ActionValue
    service_value: ActionValue = None
    observed_value: ActionValue = None
    observed_unit: str | None = None
    observed_label: str | None = None

    @property
    def service_data(self) -> dict[str, ActionValue]:
        data: dict[str, ActionValue] = {ATTR_ENTITY_ID: self.action.entity_id}
        if self.argument is not None:
            data[self.argument] = (
                self.applied_value if self.service_value is None else self.service_value
            )
        return data


@dataclass(frozen=True, slots=True)
class ExpandedActionResult:
    """Service acceptance and its immediate observation for a local response."""

    action: ExpandedAction
    requested_value: ActionValue
    requested_unit: str | None
    applied_value: ActionValue
    observed_value: ActionValue
    confirmed: bool
    speech: str
    observed_unit: str | None = None


def expanded_action_display(action: ExpandedAction) -> dict[str, object]:
    """Serialize the same action contract for preview and Decisions."""
    return asdict(action) | {
        "action_label": action.action_label,
        "option_label": action.option_label,
        "choices": action.choices,
        "read_only": action.read_only,
    }


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        result = float(value)
    except OverflowError:
        return None
    return result if isfinite(result) else None


def _visible(hass: HomeAssistant, state: State, user: User | None) -> bool:
    if state.state in _AVAILABLE:
        return False
    entity_id = state.entity_id
    exposed = hass.data.get(DATA_EXPOSED_ENTITIES)
    return (
        exposed is not None
        and exposed.async_get_should_expose(ASSISTANT, entity_id)
        and (user is None or user.permissions.check_entity(entity_id, POLICY_READ))
    )


def _can_control(user: User | None, entity_id: str) -> bool:
    return user is None or user.permissions.check_entity(entity_id, POLICY_CONTROL)


def _brightness_pct(state: State) -> int | None:
    if state.state == STATE_OFF:
        return 0
    brightness = _finite(state.attributes.get(ATTR_BRIGHTNESS))
    if state.state == STATE_ON and brightness is not None and 0 <= brightness <= 255:
        return round(brightness * 100 / 255)
    return None


def _volume_pct(state: State) -> float | None:
    volume = _finite(state.attributes.get(ATTR_MEDIA_VOLUME_LEVEL))
    return volume * 100 if volume is not None and 0 <= volume <= 1 else None


def _light_actions(
    hass: HomeAssistant, state: State, capabilities: Mapping[str, object],
) -> list[tuple[str, ActionParameter | None, str | None]]:
    """Build light actions from advertised modes and the registered services."""
    actions: list[tuple[str, ActionParameter | None, str | None]] = []
    if hass.services.has_service(LIGHT, "turn_off"):
        actions.append(("turn_off", None, None))
    if not hass.services.has_service(LIGHT, "turn_on"):
        return actions
    actions.append(("turn_on", None, None))
    attributes = state.attributes
    reported_modes = attributes.get(ATTR_SUPPORTED_COLOR_MODES)
    if reported_modes is None:
        reported_modes = capabilities.get(ATTR_SUPPORTED_COLOR_MODES)
    modes = (
        {mode for mode in reported_modes if isinstance(mode, str)}
        if isinstance(reported_modes, (list, tuple, set, frozenset)) else set()
    )
    if modes & COLOR_MODES_BRIGHTNESS:
        actions.append(("set_brightness", ActionParameter("%", 0, 100, 1), None))
        if state.state == STATE_ON and (brightness := _brightness_pct(state)) is not None:
            for operation, headroom in (
                ("raise_brightness", 100 - brightness),
                ("lower_brightness", brightness),
            ):
                if headroom > 0:
                    actions.append(
                        (operation, ActionParameter("%", 0, headroom, 1, "relative"), None)
                    )
    if ColorMode.COLOR_TEMP in modes:
        minimum = _finite(attributes.get(
            ATTR_MIN_COLOR_TEMP_KELVIN, capabilities.get(ATTR_MIN_COLOR_TEMP_KELVIN)
        ))
        maximum = _finite(attributes.get(
            ATTR_MAX_COLOR_TEMP_KELVIN, capabilities.get(ATTR_MAX_COLOR_TEMP_KELVIN)
        ))
        if minimum is not None and maximum is not None and 0 < minimum <= maximum:
            actions.append(("set_light_kelvin", ActionParameter("K", minimum, maximum, 1), None))
    if modes & COLOR_MODES_COLOR:
        actions.extend(("set_light_color", None, option) for option in _LIGHT_COLORS)
    return actions


def _entity_actions(
    hass: HomeAssistant,
    state: State,
    entry: er.RegistryEntry | None,
    *,
    origin: str | None = None,
) -> tuple[ExpandedAction, ...]:
    """Describe only registered and currently supported operations for an entity."""
    if entry is not None and entry.disabled:
        return ()
    attributes = state.attributes
    capabilities = entry.capabilities if entry and entry.capabilities else {}
    features = attributes.get(ATTR_SUPPORTED_FEATURES)
    if features is None and entry:
        features = entry.supported_features
    features = features if isinstance(features, int) and not isinstance(features, bool) else 0
    services = hass.services
    actions: list[tuple[str, ActionParameter | None, str | None]] = []
    if state.domain == CLIMATE:
        group: ExpandedGroup = "climate"
        actions.extend(
            (operation, None, None)
            for operation, flag in (
                ("turn_on", ClimateEntityFeature.TURN_ON),
                ("turn_off", ClimateEntityFeature.TURN_OFF),
            )
            if flag & features and services.has_service(CLIMATE, operation)
        )
        modes = attributes.get(ATTR_HVAC_MODES, capabilities.get(ATTR_HVAC_MODES))
        if isinstance(modes, (list, tuple)) and services.has_service(CLIMATE, "set_hvac_mode"):
            available = dict.fromkeys(
                mode for mode in modes if isinstance(mode, str) and mode in _HVAC_LABELS
            )
            actions.extend(("set_hvac_mode", None, mode) for mode in available)
        minimum = _finite(attributes.get(ATTR_MIN_TEMP, capabilities.get(ATTR_MIN_TEMP)))
        maximum = _finite(attributes.get(ATTR_MAX_TEMP, capabilities.get(ATTR_MAX_TEMP)))
        if (
            ClimateEntityFeature.TARGET_TEMPERATURE & features
            and services.has_service(CLIMATE, "set_temperature")
            and minimum is not None
            and maximum is not None
            and minimum <= maximum
        ):
            step = _finite(
                attributes.get(ATTR_TARGET_TEMP_STEP, capabilities.get(ATTR_TARGET_TEMP_STEP))
            )
            unit = hass.config.units.temperature_unit
            parameter = ActionParameter(unit, minimum, maximum, step if step and step > 0 else None)
            actions.append(("set_temperature", parameter, None))
            target = _finite(attributes.get(ATTR_TEMPERATURE))
            if target is not None and minimum <= target <= maximum:
                for operation, headroom in (
                    ("raise_temperature", maximum - target),
                    ("lower_temperature", target - minimum),
                ):
                    if headroom > 0:
                        actions.append(
                            (
                                operation,
                                replace(parameter, minimum=0, maximum=headroom, mode="relative"),
                                None,
                            )
                        )
    elif state.domain == COVER:
        group = "cover"
        device_class = attributes.get(ATTR_DEVICE_CLASS)
        if device_class is None and entry:
            device_class = entry.device_class or entry.original_device_class
        if device_class is not None and device_class not in _WINDOW_COVERINGS:
            return ()
        actions.extend(
            (operation, None, None)
            for operation, flag in (
                ("open_cover", CoverEntityFeature.OPEN),
                ("close_cover", CoverEntityFeature.CLOSE),
                ("stop_cover", CoverEntityFeature.STOP),
            )
            if flag & features and services.has_service(COVER, operation)
        )
        if CoverEntityFeature.SET_POSITION & features and services.has_service(
            COVER, "set_cover_position"
        ):
            step = _finite(attributes.get("position_step", capabilities.get("position_step")))
            # HA's position service accepts an integer. Use a larger step only
            # when an integration explicitly advertises one for this entity.
            step = step if step and 1 <= step <= 100 and step.is_integer() else 1
            actions.append(("set_cover_position", ActionParameter("%", 0, 100, step), None))
    elif state.domain == LIGHT:
        group = "light"
        actions = _light_actions(hass, state, capabilities)
    elif state.domain == MEDIA_PLAYER:
        group = "media_player"
        if features & MediaPlayerEntityFeature.VOLUME_SET and services.has_service(
            MEDIA_PLAYER, "volume_set"
        ):
            parameter = ActionParameter("%", 0, 100, None)
            actions.append(("set_volume", parameter, None))
            if _volume_pct(state) is not None:
                relative = replace(parameter, mode="relative")
                actions.extend((operation, relative, None) for operation in ("raise_volume", "lower_volume"))
    elif state.domain in CONTROL_DOMAINS:
        group = "input_number" if state.domain in ("input_number", "number") else "select"
        actions = [
            (op, ActionParameter(**asdict(param)) if param is not None else None, option)
            for op, param, option in control_actions(hass, state, capabilities)
        ]
    elif state.domain in READ_DOMAINS:
        group = "sensor" if state.domain in ("sensor", "binary_sensor") else "switch"
        actions = [(op, None, None) for op in read_control_actions(hass, state, capabilities)]
    elif state.domain in FAN_TIMER_DOMAINS:
        group = "fan" if state.domain == "fan" else "timer"
        actions = [
            (op, ActionParameter(**asdict(param)) if param is not None else None, option)
            for op, param, option in fan_timer_actions(hass, state, capabilities, features=features)
        ]
    else:
        return ()

    if not actions:
        return ()
    area_id = er.async_get_effective_area_id(hass, entry) if entry else None
    area = ar.async_get(hass).async_get_area(area_id) if area_id is not None else None
    area_id = area_id if area else None
    aliases = tuple(
        sorted(
            {
                alias for alias in intent.async_get_entity_aliases(hass, entry, state=state)
                if alias != state.name
            },
            key=str.casefold,
        )
    )
    area_aliases = tuple(sorted(area.aliases, key=str.casefold)) if area else ()
    device_class = attributes.get(ATTR_DEVICE_CLASS)
    if not isinstance(device_class, str) and entry is not None:
        device_class = entry.device_class or entry.original_device_class
    return tuple(
        ExpandedAction(
            id=f"{state.entity_id}:{operation}" + (f":{option}" if option else ""),
            group=group,
            operation=operation,
            entity_id=state.entity_id,
            name=state.name,
            area_id=area_id,
            area_name=area.name if area else None,
            aliases=aliases,
            area_aliases=area_aliases,
            origin_match=origin is not None and area_id == origin,
            parameter=parameter,
            option=option,
            device_class=device_class if isinstance(device_class, str) else None,
        )
        for operation, parameter, option in actions
    )


async def async_expanded_actions(
    hass: HomeAssistant,
    *,
    device_id: str | None = None,
    user_id: str | None = None,
    area_id: str | None = None,
    llm_apis: str | Sequence[str] | None = None,
    scene_selectors: Collection[str] = (),
    control_policy: OriginControlPolicy | None = None,
) -> tuple[ExpandedAction, ...]:
    """List available actions with origin priority and other rooms still eligible."""
    selected_apis = (llm_apis,) if isinstance(llm_apis, str) else llm_apis or ()
    control_enabled = llm.LLM_API_ASSIST in selected_apis
    user = await hass.auth.async_get_user(user_id) if user_id is not None else None
    if user_id is not None and (user is None or not user.is_active):
        return ()
    origin = area_id if area_id is not None else async_origin_area_id(hass, device_id)
    registry = er.async_get(hass)
    actions = [
        replace(action, requires_explicit_control=True)
        if action.group == "select" and action.entity_id in scene_selectors else action
        for state in hass.states.async_all(
            (CLIMATE, COVER, LIGHT, MEDIA_PLAYER, *CONTROL_DOMAINS, *READ_DOMAINS, *FAN_TIMER_DOMAINS)
        )
        if _visible(hass, state, user)
        for action in _entity_actions(
            hass, state, registry.async_get(state.entity_id), origin=origin
        )
        if action.read_only or (
            control_enabled
            and _can_control(user, state.entity_id)
            and (control_policy is None or control_policy.allows_direct(hass, state.entity_id))
        )
    ]
    return tuple(
        sorted(
            actions,
            key=lambda row: (
                not row.origin_match, row.group, (row.area_name or "").casefold(), row.id
            ),
        )
    )


def async_expanded_area_names(hass: HomeAssistant) -> dict[str, tuple[str, ...]]:
    """Recognize explicitly named rooms even when they have no eligible actions."""
    return {
        area.id: (area.name, *area.aliases)
        for area in ar.async_get(hass).async_list_areas()
    }


_UNIT_NAMES = {"percent": "%", "celsius": "°C", "fahrenheit": "°F", "kelvin": "K"}


def _numeric_target(
    state: State, action: ExpandedAction, value: float, unit: str | None
) -> float:
    parameter = action.parameter
    if parameter is None:
        raise ValueError("This action has no numeric parameter.")
    relative = parameter.mode == "relative"
    specified = _UNIT_NAMES.get(unit, unit) if unit else None
    if action.operation == "set_light_kelvin" and specified != "K":
        raise ValueError("Light color temperature requires an explicit Kelvin value.")
    if specified == "degrees":
        if parameter.unit not in ("°C", "°F", "K"):
            raise ValueError("Degrees are not applicable to this action.")
        specified = parameter.unit
    if specified is not None and specified != parameter.unit:
        units = {specified, parameter.unit}
        offset = 0 if relative else 32
        if units != {"°C", "°F"}:
            raise ValueError("The confirmed value uses an incompatible unit.")
        value = (value - offset) * 5 / 9 if specified == "°F" else value * 9 / 5 + offset
    if relative:
        if value <= 0 or value > parameter.maximum:
            raise ValueError("The confirmed change is outside the remaining range.")
        if action.group == LIGHT:
            target = _brightness_pct(state)
        elif action.group == MEDIA_PLAYER:
            target = _volume_pct(state)
        else:
            target = _finite(state.attributes.get(ATTR_TEMPERATURE))
        if target is None:
            raise ValueError("The current value is unavailable.")
        value = target + value if action.operation.startswith("raise_") else target - value
        if action.group == MEDIA_PLAYER:
            value = max(0, min(100, value))
    return value


async def async_plan_expanded_action(
    hass: HomeAssistant,
    action: ExpandedAction,
    *,
    user_id: str | None = None,
    value: ActionValue = None,
    unit: str | None = None,
    round_ties_up: bool = False,
    control_policy: OriginControlPolicy | None = None,
) -> ExpandedActionPlan | ActionFailure:
    """Revalidate availability, permissions, units and limits without dispatching."""
    user = await hass.auth.async_get_user(user_id) if user_id is not None else None
    if user_id is not None and (user is None or not user.is_active):
        return ActionFailure(action.operation, "The user cannot control the requested device.")
    state = hass.states.get(action.entity_id)
    if state is None or not _visible(hass, state, user):
        return ActionFailure(
            action.operation, "The target is currently unavailable or not authorized for Assist."
        )
    if not action.read_only:
        if not _can_control(user, state.entity_id):
            return ActionFailure(action.operation, "The user cannot control the requested device.")
        if control_policy is not None and not control_policy.allows_direct(hass, state.entity_id):
            return ActionFailure(action.operation, "The origin cannot control the requested device.")
    entry = er.async_get(hass).async_get(state.entity_id)
    options = _entity_actions(
        hass,
        state,
        entry,
        origin=action.area_id if action.origin_match else None,
    )
    live = next((candidate for candidate in options if candidate.id == action.id), None)
    if live is None:
        return ActionFailure(
            action.operation, "The requested operation is no longer supported.", action.entity_id
        )

    operation = live.operation
    if live.read_only:
        if value is not None or unit is not None:
            return ActionFailure(operation, "This query does not accept a value.", live.entity_id)
        language = hass.config.language
        if operation == "read_timer_remaining":
            observed, confirmed = observe_fan_timer_action(state, operation, None)
            if not confirmed or type(observed) is not int:
                return ActionFailure(operation, "The remaining time is unavailable.", live.entity_id)
            observed_unit = "s"
            speech = timer_remaining_speech(state.name, observed, language)
        else:
            reading = read_entity_state(
                state, language, capabilities=entry.capabilities if entry else None
            )
            if reading is None:
                return ActionFailure(operation, "The current reading is unavailable.", live.entity_id)
            observed, observed_unit, speech = reading.value, reading.unit, reading.speech
        return ExpandedActionPlan(
            live, None, None, None, None, None,
            observed_value=observed, observed_unit=observed_unit, observed_label=speech,
        )
    if state.domain in FAN_TIMER_DOMAINS:
        parameter = FanTimerParameter(**asdict(live.parameter)) if live.parameter else None
        try:
            fan_timer = plan_fan_timer_action(
                state, operation, parameter, option=live.option, value=value,
                unit=unit, round_ties_up=round_ties_up,
            )
        except ValueError as err:
            return ActionFailure(operation, str(err), live.entity_id)
        return ExpandedActionPlan(
            live, fan_timer.service, fan_timer.argument, fan_timer.requested_value,
            fan_timer.requested_unit, fan_timer.applied_value, service_value=fan_timer.service_value,
        )
    if state.domain in CONTROL_DOMAINS:
        parameter = ControlParameter(**asdict(live.parameter)) if live.parameter else None
        try:
            control = plan_control_action(
                state, operation, parameter, option=live.option, value=value, unit=unit,
                round_ties_up=round_ties_up, capabilities=entry.capabilities if entry else None,
            )
        except ValueError as err:
            return ActionFailure(operation, str(err), live.entity_id)
        return ExpandedActionPlan(
            replace(live, requires_explicit_control=action.requires_explicit_control),
            control.service, control.argument, control.requested_value,
            control.requested_unit, control.applied_value,
        )
    if live.parameter is not None:
        amount = _finite(value)
        if amount is None:
            return ActionFailure(operation, "A confirmed numeric value is required.", live.entity_id)
        absolute = live.parameter
        if live.parameter.mode == "relative":
            setter = {LIGHT: "set_brightness", MEDIA_PLAYER: "set_volume"}.get(
                live.group, "set_temperature"
            )
            absolute = next(
                (option.parameter for option in options if option.operation == setter), None
            )
        if absolute is None:
            return ActionFailure(
                operation, "The device no longer advertises its limits.", live.entity_id
            )
        try:
            # A relative amount uses the same device grid as an absolute setting.
            limit_checked = _numeric_target(state, live, amount, unit)
            if absolute.step is not None:
                limit_checked = quantize_numeric_value(
                    limit_checked, absolute.step, minimum=absolute.minimum,
                    maximum=absolute.maximum, ties_up=round_ties_up,
                )
            else:
                limit_checked = validate_numeric_value(
                    limit_checked, absolute.minimum, absolute.maximum
                )
        except ValueError as err:
            return ActionFailure(operation, str(err), live.entity_id)
        if live.group == COVER:
            return ExpandedActionPlan(
                live, operation, ATTR_POSITION, amount, unit, int(limit_checked)
            )
        if live.group == LIGHT:
            argument = (
                ATTR_COLOR_TEMP_KELVIN if operation == "set_light_kelvin" else ATTR_BRIGHTNESS_PCT
            )
            return ExpandedActionPlan(live, "turn_on", argument, amount, unit, int(limit_checked))
        if live.group == MEDIA_PLAYER:
            return ExpandedActionPlan(
                live, "volume_set", ATTR_MEDIA_VOLUME_LEVEL, amount, unit,
                limit_checked, service_value=limit_checked / 100,
            )
        return ExpandedActionPlan(
            live, "set_temperature", ATTR_TEMPERATURE, amount, unit, limit_checked
        )

    if live.option is not None:
        if value not in (live.option, None) or unit is not None:
            return ActionFailure(
                operation, "The selected action does not match the confirmed option.", live.entity_id
            )
        if operation == "set_light_color":
            return ExpandedActionPlan(
                live, "turn_on", ATTR_RGB_COLOR, live.option, None, live.option,
                service_value=_LIGHT_COLORS[live.option][1],
            )
        return ExpandedActionPlan(live, operation, "hvac_mode", live.option, None, live.option)
    if value is not None or unit is not None:
        return ActionFailure(operation, "This action does not accept a value.", live.entity_id)
    return ExpandedActionPlan(live, operation, None, None, None, None)


def _observed(state: State | None, plan: ExpandedActionPlan) -> tuple[ActionValue, bool]:
    if state is None or state.state in _AVAILABLE:
        return None, False
    if state.domain in CONTROL_DOMAINS:
        return observe_control_action(state, plan.service, plan.applied_value)
    if state.domain in FAN_TIMER_DOMAINS:
        return observe_fan_timer_action(state, plan.action.operation, plan.applied_value)
    if plan.argument == ATTR_MEDIA_VOLUME_LEVEL:
        volume = _volume_pct(state)
        return volume, (
            volume is not None and isinstance(plan.applied_value, (int, float))
            and isclose(volume, plan.applied_value, rel_tol=0, abs_tol=1e-6)
        )
    numeric_state_attributes = {
        ATTR_TEMPERATURE: ATTR_TEMPERATURE,
        ATTR_POSITION: ATTR_CURRENT_POSITION,
        ATTR_COLOR_TEMP_KELVIN: ATTR_COLOR_TEMP_KELVIN,
    }
    if plan.argument == ATTR_BRIGHTNESS_PCT or plan.argument in numeric_state_attributes:
        observed = (
            _brightness_pct(state) if plan.argument == ATTR_BRIGHTNESS_PCT
            else _finite(state.attributes.get(numeric_state_attributes[plan.argument]))
        )
        return observed, (
            observed is not None
            and isinstance(plan.applied_value, (int, float))
            and isclose(observed, plan.applied_value, rel_tol=0, abs_tol=1e-6)
            and (plan.argument != ATTR_COLOR_TEMP_KELVIN or state.state == STATE_ON)
        )
    if plan.argument == ATTR_RGB_COLOR:
        rgb = state.attributes.get(ATTR_RGB_COLOR)
        expected = plan.service_value
        if (
            not isinstance(rgb, (list, tuple)) or len(rgb) != 3
            or any(type(part) is not int or not 0 <= part <= 255 for part in rgb)
            or not isinstance(expected, tuple)
        ):
            return None, False
        observed_rgb = (rgb[0], rgb[1], rgb[2])
        return observed_rgb, state.state == STATE_ON and all(
            abs(actual - target) <= 5 for actual, target in zip(observed_rgb, expected, strict=True)
        )
    return state.state, {
        "turn_on": state.state == STATE_ON if plan.action.group == LIGHT else state.state != STATE_OFF,
        "turn_off": state.state == STATE_OFF,
        "set_hvac_mode": state.state == plan.applied_value,
        "open_cover": state.state in ("open", "opening"),
        "close_cover": state.state in ("closed", "closing"),
        "stop_cover": state.state in ("open", "closed"),
    }.get(plan.service, False)


def _speech(plan: ExpandedActionPlan, confirmed: bool, language: str) -> str:
    action = plan.action
    portuguese = language.casefold().partition("-")[0].partition("_")[0] == "pt"
    if action.operation == "turn_on":
        return f"Liguei {action.name}." if portuguese else f"I turned on {action.name}."
    if action.operation == "turn_off":
        return f"Desliguei {action.name}." if portuguese else f"I turned off {action.name}."
    if action.group in ("fan", "timer"):
        applied = plan.applied_value
        return fan_timer_speech(
            action.name, action.operation, applied if not isinstance(applied, tuple) else None,
            confirmed, language,
        )
    value = plan.applied_value
    if isinstance(value, (int, float)) and action.parameter is not None:
        displayed = f"{value:g}"
        unit = action.parameter.unit
        if portuguese:
            displayed = displayed.replace(".", ",")
            unit = {
                "%": "por cento", "°C": "graus Celsius", "°F": "graus Fahrenheit",
                "K": "kelvin",
            }.get(unit, unit)
            if action.group == MEDIA_PLAYER:
                verb = "Ajustei o volume" if confirmed else "Enviei o ajuste de volume"
                return f"{verb} de {action.name} para {displayed} {unit}."
            if action.group == LIGHT and plan.argument == ATTR_BRIGHTNESS_PCT:
                if confirmed and value == 0:
                    return f"Desliguei {action.name}."
                verb = "Ajustei" if confirmed else "Enviei o ajuste de"
                return f"{verb} o brilho de {action.name} para {displayed} {unit}."
            verb = "Ajustei" if confirmed else "Enviei o ajuste de"
            return f"{verb} {action.name} para {displayed}{' ' + unit if unit else ''}."
        verb = "Set" if confirmed else "Requested"
        if action.group == MEDIA_PLAYER:
            return f"{verb} the volume of {action.name} to {displayed} percent."
        return f"{verb} {action.name} to {displayed}{' ' + unit if unit else ''}."
    if portuguese:
        if confirmed and action.operation == "set_light_color":
            return f"{action.name} ficou na cor {action.option_label}."
        if confirmed and action.operation == "select_option":
            return f"Selecionei {action.option_label} em {action.name}."
        completed = {
            "open_cover": "abertura solicitada",
            "close_cover": "fechamento solicitado",
            "stop_cover": "movimento interrompido",
            "set_hvac_mode": f"modo {_HVAC_LABELS.get(action.option or '', '')} ativado",
        }
        if confirmed:
            return f"{action.name}: {completed[plan.service]}."
        return f"Enviei o comando para {action.name}."
    return (
        f"Command confirmed for {action.name}."
        if confirmed
        else f"Command sent to {action.name}."
    )


async def async_execute_expanded_action(
    hass: HomeAssistant,
    user_input: ConversationInput,
    action: ExpandedAction,
    *,
    value: ActionValue = None,
    unit: str | None = None,
    round_ties_up: bool = False,
    control_policy: OriginControlPolicy | None = None,
) -> ExpandedActionResult | ActionFailure:
    """Validate and dispatch one action, then report only what HA confirms."""
    language = hass.config.language if user_input.language == "*" else user_input.language
    if action.read_only:
        plan = await async_plan_expanded_action(
            hass, action, user_id=user_input.context.user_id, value=value, unit=unit,
        )
        if isinstance(plan, ActionFailure):
            return plan
        speech = plan.observed_label
        if language != hass.config.language:
            if action.operation == "read_timer_remaining" and type(plan.observed_value) is int:
                speech = timer_remaining_speech(action.name, plan.observed_value, language)
            else:
                state = hass.states.get(action.entity_id)
                entry = er.async_get(hass).async_get(action.entity_id)
                reading = read_entity_state(
                    state, language, capabilities=entry.capabilities if entry else None
                ) if state is not None else None
                if reading is not None:
                    speech = reading.speech
        if speech is None:
            return ActionFailure(action.operation, "The current reading is unavailable.", action.entity_id)
        return ExpandedActionResult(
            plan.action, None, None, None, plan.observed_value, True, speech,
            observed_unit=plan.observed_unit,
        )
    locks: dict[str, Lock] = hass.data.setdefault(_LOCKS, {})
    async with locks.setdefault(action.entity_id, Lock()):
        plan = await async_plan_expanded_action(
            hass, action, user_id=user_input.context.user_id, value=value, unit=unit,
            round_ties_up=round_ties_up,
            control_policy=control_policy,
        )
        if isinstance(plan, ActionFailure):
            return plan
        if plan.service is None:
            return ActionFailure(action.operation, "The action has no write service.", action.entity_id)
        try:
            await hass.services.async_call(
                plan.action.entity_id.partition(".")[0], plan.service, plan.service_data,
                blocking=True, context=user_input.context,
            )
        except ServiceValidationError:
            return ActionFailure(
                action.operation, "Home Assistant rejected the operation.", action.entity_id
            )
        except Exception:
            LOGGER.exception("Expanded action %s failed for %s", action.operation, action.entity_id)
            return ActionFailure(
                action.operation, "Home Assistant could not confirm the operation.",
                action.entity_id, may_have_run=True,
            )
        observed, confirmed = _observed(hass.states.get(action.entity_id), plan)

    return ExpandedActionResult(
        plan.action, plan.requested_value, plan.requested_unit, plan.applied_value,
        observed, confirmed, _speech(plan, confirmed, language),
    )
