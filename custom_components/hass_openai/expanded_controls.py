"""Plan generic selector and numeric control actions from Home Assistant state."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from math import isclose, isfinite
from typing import Literal

from homeassistant.components.input_number.const import (
    ATTR_VALUE,
    CONF_MAX,
    CONF_MIN,
    CONF_STEP,
    DOMAIN as INPUT_NUMBER,
    SERVICE_SET_VALUE,
)
from homeassistant.components.input_select.const import DOMAIN as INPUT_SELECT
from homeassistant.components.number.const import (
    ATTR_MAX as NUMBER_MAX,
    ATTR_MIN as NUMBER_MIN,
    ATTR_STEP as NUMBER_STEP,
    ATTR_VALUE as NUMBER_VALUE,
    DOMAIN as NUMBER,
    SERVICE_SET_VALUE as NUMBER_SET_VALUE,
)
from homeassistant.components.select.const import ATTR_OPTIONS, DOMAIN as SELECT
from homeassistant.const import (
    ATTR_OPTION,
    ATTR_UNIT_OF_MEASUREMENT,
    SERVICE_SELECT_OPTION,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, State

from .expanded_numbers import quantize_numeric_value

CONTROL_DOMAINS = (SELECT, INPUT_SELECT, INPUT_NUMBER, NUMBER)
_SELECTORS = (SELECT, INPUT_SELECT)
_UNAVAILABLE = (STATE_UNKNOWN, STATE_UNAVAILABLE)
_NUMERIC_OPERATIONS = ("set_input_number", "raise_input_number", "lower_input_number")
_NUMBER_SCHEMA = {
    INPUT_NUMBER: (CONF_MIN, CONF_MAX, CONF_STEP, SERVICE_SET_VALUE, ATTR_VALUE),
    NUMBER: (NUMBER_MIN, NUMBER_MAX, NUMBER_STEP, NUMBER_SET_VALUE, NUMBER_VALUE),
}
_UNITS = {
    "%": "%", "percent": "%", "por cento": "%",
    "°c": "°C", "celsius": "°C",
    "°f": "°F", "fahrenheit": "°F",
    "k": "K", "kelvin": "K",
    "s": "s", "seconds": "s",
    "min": "min", "minutes": "min",
    "h": "h", "hours": "h",
}
_TIME_FACTORS = {"s": 1, "min": 60, "h": 3600}


@dataclass(frozen=True, slots=True)
class ControlParameter:
    """The numeric bounds advertised in the control's Home Assistant state."""

    unit: str
    minimum: float
    maximum: float
    step: float
    mode: Literal["absolute", "relative"] = "absolute"


@dataclass(frozen=True, slots=True)
class ControlPlan:
    """One native service and the values confirmed before its execution."""

    service: str
    argument: str
    requested_value: str | float
    requested_unit: str | None
    applied_value: str | float


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if isfinite(number) else None


def _options(state: State) -> tuple[str, ...]:
    # The state is authoritative because the option list can change at runtime.
    options = state.attributes.get(ATTR_OPTIONS)
    if not isinstance(options, (list, tuple)):
        return ()
    return tuple(dict.fromkeys(
        option for option in options if isinstance(option, str) and option.strip()
    ))


def _number_parameter(
    state: State, capabilities: Mapping[str, object],
) -> ControlParameter | None:
    attributes = state.attributes
    min_key, max_key, step_key, _, _ = _NUMBER_SCHEMA[state.domain]
    minimum = _finite_number(attributes.get(min_key, capabilities.get(min_key)))
    maximum = _finite_number(attributes.get(max_key, capabilities.get(max_key)))
    step = _finite_number(attributes.get(step_key, capabilities.get(step_key)))
    if minimum is None or maximum is None or step is None or minimum >= maximum or step <= 0:
        return None
    unit = attributes.get(ATTR_UNIT_OF_MEASUREMENT, capabilities.get(ATTR_UNIT_OF_MEASUREMENT))
    return ControlParameter(unit if isinstance(unit, str) else "", minimum, maximum, step)


def control_actions(
    hass: HomeAssistant, state: State, capabilities: Mapping[str, object],
) -> list[tuple[str, ControlParameter | None, str | None]]:
    """Offer only available operations and currently valid enumerated options."""
    if state.state in _UNAVAILABLE:
        return []
    if state.domain in _SELECTORS and hass.services.has_service(state.domain, SERVICE_SELECT_OPTION):
        return [(SERVICE_SELECT_OPTION, None, option) for option in _options(state)]
    schema = _NUMBER_SCHEMA.get(state.domain)
    if schema is None:
        return []
    current = _finite_number(state.state)
    actions: list[tuple[str, ControlParameter | None, str | None]] = []
    if current is not None:
        actions.append(("read_state", None, None))
    if not hass.services.has_service(state.domain, schema[3]):
        return actions
    parameter = _number_parameter(state, capabilities)
    if parameter is None:
        return actions
    actions.append(("set_input_number", parameter, None))
    if current is not None and parameter.minimum <= current <= parameter.maximum:
        for operation, headroom in (
            ("raise_input_number", parameter.maximum - current),
            ("lower_input_number", current - parameter.minimum),
        ):
            if headroom > 0 and isfinite(headroom):
                actions.append((
                    operation, ControlParameter(parameter.unit, 0, headroom, parameter.step, "relative"), None,
                ))
    return actions


def _normalized_unit(unit: str) -> str:
    token = unit.strip().casefold()
    return _UNITS.get(token, token)


def control_units_compatible(target: str, unit: str | None) -> bool:
    """Check a recognized spoken unit against the control's advertised unit."""
    if unit is None:
        return True
    target, source = _normalized_unit(target), _normalized_unit(unit)
    temperatures = {"°C", "°F"}
    if source == "degrees":
        return target in temperatures
    return bool(target) and (
        source == target
        or {source, target} <= temperatures
        or (source in _TIME_FACTORS and target in _TIME_FACTORS)
    )


def plan_control_action(
    state: State,
    operation: str,
    parameter: ControlParameter | None,
    *,
    option: str | None = None,
    value: object = None,
    unit: str | None = None,
    round_ties_up: bool = False,
    capabilities: Mapping[str, object] | None = None,
) -> ControlPlan:
    """Resolve a valid native service without performing a write."""
    if state.state in _UNAVAILABLE:
        raise ValueError("The control is currently unavailable.")
    if state.domain in _SELECTORS and operation == SERVICE_SELECT_OPTION:
        if option not in _options(state) or value not in (None, option) or unit is not None:
            raise ValueError("The selected option is no longer available.")
        return ControlPlan(SERVICE_SELECT_OPTION, ATTR_OPTION, option, None, option)

    schema = _NUMBER_SCHEMA.get(state.domain)
    if schema is None or operation not in _NUMERIC_OPERATIONS or option is not None:
        raise ValueError("This operation is not supported by the control.")

    absolute = _number_parameter(state, capabilities or {})
    if absolute is None or parameter is None:
        raise ValueError("The control no longer advertises its numeric limits.")
    if not isinstance(value, (int, float)) or (requested := _finite_number(value)) is None:
        raise ValueError("A confirmed numeric value is required.")
    if not control_units_compatible(absolute.unit, unit):
        raise ValueError("The confirmed value uses an incompatible unit.")
    relative = operation != "set_input_number"
    source = _normalized_unit(unit) if unit else None
    target = _normalized_unit(absolute.unit)
    try:
        amount = Decimal(str(requested))
        if source == "°F" and target == "°C":
            amount = (amount if relative else amount - 32) * 5 / 9
        elif source == "°C" and target == "°F":
            amount = amount * 9 / 5 + (0 if relative else 32)
        elif source is not None and source in _TIME_FACTORS and target in _TIME_FACTORS:
            amount = amount * _TIME_FACTORS[source] / _TIME_FACTORS[target]
        if relative:
            current = _finite_number(state.state)
            if current is None or not absolute.minimum <= current <= absolute.maximum or amount <= 0:
                raise ValueError("A positive adjustment and an available current value are required.")
            initial = Decimal(str(current))
            amount = initial + amount if operation == "raise_input_number" else initial - amount
        applied = quantize_numeric_value(
            float(amount), absolute.step, minimum=absolute.minimum, maximum=absolute.maximum,
            ties_up=round_ties_up,
        )
        # Quantizing an off-grid current value must not reverse the requested direction.
        if relative and (
            (operation == "raise_input_number" and applied < current)
            or (operation == "lower_input_number" and applied > current)
        ):
            raise ValueError("The adjustment is too small for the control's step.")
    except (InvalidOperation, OverflowError) as err:
        raise ValueError("The confirmed value could not be applied to the control.") from err
    return ControlPlan(schema[3], schema[4], requested, unit, applied)


def observe_control_action(
    state: State | None, service: str, applied_value: object,
) -> tuple[str | float | None, bool]:
    """Read the resulting state without treating acceptance as confirmation."""
    if state is None or state.state in _UNAVAILABLE:
        return None, False
    if state.domain in _SELECTORS and service == SERVICE_SELECT_OPTION:
        return state.state, state.state == applied_value
    schema = _NUMBER_SCHEMA.get(state.domain)
    if schema is not None and service == schema[3]:
        actual = _finite_number(state.state)
        expected = _finite_number(applied_value)
        return actual, (
            actual is not None and expected is not None
            and isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-9)
        )
    return None, False
