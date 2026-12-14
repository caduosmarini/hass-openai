"""Plan and observe fan and registered timer actions without performing writes."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_FLOOR, Decimal
from math import ceil, isfinite
from typing import Literal

from homeassistant.components.fan.const import (
    ATTR_OSCILLATING,
    ATTR_PERCENTAGE,
    ATTR_PERCENTAGE_STEP,
    DOMAIN as FAN,
    SERVICE_OSCILLATE,
    SERVICE_SET_PERCENTAGE,
    FanEntityFeature,
)
from homeassistant.components.timer.const import (
    DOMAIN as TIMER,
    SERVICE_CANCEL,
    SERVICE_PAUSE,
    SERVICE_START,
    STATUS_ACTIVE,
    STATUS_IDLE,
    STATUS_PAUSED,
    TimerEntityStateAttribute,
    TimerServiceArgument,
)
from homeassistant.const import (
    ATTR_SUPPORTED_FEATURES,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, State

from .expanded_numbers import validate_numeric_value

FAN_TIMER_DOMAINS = (FAN, TIMER)
TIMER_DURATION_UNITS = {
    "s": 1, "seconds": 1, "min": 60, "minutes": 60, "h": 3600, "hours": 3600,
}
_UNAVAILABLE = (STATE_UNAVAILABLE, STATE_UNKNOWN)
_FAN_SPEEDS = ("set_fan_percentage", "raise_fan_percentage", "lower_fan_percentage")
_TIMER_STATES = (STATUS_ACTIVE, STATUS_IDLE, STATUS_PAUSED)

type PlannedValue = str | int | float | None


@dataclass(frozen=True, slots=True)
class FanTimerParameter:
    """Numeric limits offered to Decisions for one device action."""

    unit: str
    minimum: float
    maximum: float
    step: float
    mode: Literal["absolute", "relative"] = "absolute"


@dataclass(frozen=True, slots=True)
class FanTimerPlan:
    """A read or one validated service call with structured value evidence."""

    service: str | None
    argument: str | None
    requested_value: PlannedValue = None
    requested_unit: str | None = None
    applied_value: PlannedValue = None
    service_value: str | int | bool | None = None


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        return None
    try:
        result = float(value)
    except OverflowError:
        return None
    return result if isfinite(result) else None


def _percentage(state: State) -> float | None:
    if state.state == STATE_OFF:
        return 0
    result = _finite(state.attributes.get(ATTR_PERCENTAGE))
    if state.state == STATE_ON and result is not None and 0 <= result <= 100:
        return result
    return None


def _max_timer_seconds() -> int:
    # Timer.async_start computes a UTC finish datetime from the duration.
    supported = datetime.max.replace(tzinfo=UTC) - datetime.now(UTC).replace(microsecond=0)
    return supported.days * 86400 + supported.seconds


def fan_timer_actions(
    hass: HomeAssistant,
    state: State,
    capabilities: Mapping[str, object],
    *,
    features: int | None = None,
) -> list[tuple[str, FanTimerParameter | None, str | None]]:
    """Offer only actions supported by the entity and registered in its domain."""
    if state.state in _UNAVAILABLE:
        return []
    actions: list[tuple[str, FanTimerParameter | None, str | None]] = []
    if state.domain == TIMER and state.state in _TIMER_STATES:
        if timer_remaining(state) is not None:
            actions.append(("read_timer_remaining", None, None))
        if hass.services.has_service(TIMER, SERVICE_START):
            actions.append((
                "start_timer", FanTimerParameter("s", 1, _max_timer_seconds(), 1), None,
            ))
        if state.state == STATUS_ACTIVE and hass.services.has_service(TIMER, SERVICE_PAUSE):
            actions.append(("pause_timer", None, None))
        if state.state in (STATUS_ACTIVE, STATUS_PAUSED) and hass.services.has_service(
            TIMER, SERVICE_CANCEL
        ):
            actions.append(("cancel_timer", None, None))
        return actions
    if state.domain != FAN:
        return actions
    if features is None:
        reported = state.attributes.get(ATTR_SUPPORTED_FEATURES)
        features = reported if isinstance(reported, int) and not isinstance(reported, bool) else 0
    for operation, flag in (
        (SERVICE_TURN_ON, FanEntityFeature.TURN_ON),
        (SERVICE_TURN_OFF, FanEntityFeature.TURN_OFF),
    ):
        if flag & features and hass.services.has_service(FAN, operation):
            actions.append((operation, None, None))
    if FanEntityFeature.SET_SPEED & features and hass.services.has_service(
        FAN, SERVICE_SET_PERCENTAGE
    ):
        step = _finite(state.attributes.get(
            ATTR_PERCENTAGE_STEP, capabilities.get(ATTR_PERCENTAGE_STEP)
        ))
        step = step if step is not None and 1 <= step <= 100 else 1
        actions.append(("set_fan_percentage", FanTimerParameter("%", 0, 100, step), None))
        if state.state == STATE_ON and (percentage := _percentage(state)) is not None:
            for operation, headroom in (
                ("raise_fan_percentage", 100 - percentage),
                ("lower_fan_percentage", percentage),
            ):
                if headroom > 0:
                    actions.append((
                        operation, FanTimerParameter("%", 0, headroom, step, "relative"), None,
                    ))
    if FanEntityFeature.OSCILLATE & features and hass.services.has_service(FAN, SERVICE_OSCILLATE):
        actions.extend(("set_fan_oscillation", None, value) for value in ("on", "off"))
    return actions


def _nearest_fan_percentage(value: float, step: float, *, ties_up: bool) -> int:
    """Pick a representable speed, with off and full speed as exact endpoints."""
    validate_numeric_value(value, 0, 100)
    if not 1 <= step <= 100:
        raise ValueError("The fan reported an invalid percentage step.")
    if value in (0, 100):
        return int(value)
    requested, interval = Decimal(str(value)), Decimal(str(step))
    index = (requested / interval).to_integral_value(rounding=ROUND_FLOOR)
    # HA normalizes a fan speed to an integer percentage. Zero turns it off, so
    # only choose zero for an explicit zero target.
    levels = {
        min(100, max(1, round(max(i, 1) * interval))) for i in (index, index + 1)
    }
    return min(levels, key=lambda level: (abs(requested - level), -level if ties_up else level))


def _timer_duration_seconds(amount: float, unit: str | None) -> int:
    if unit not in TIMER_DURATION_UNITS:
        raise ValueError("Specify a duration in seconds, minutes or hours.")
    seconds = Decimal(str(amount)) * TIMER_DURATION_UNITS[unit]
    if seconds <= 0 or seconds > _max_timer_seconds() or seconds % 1:
        raise ValueError("The timer duration must be a supported number of whole seconds.")
    return int(seconds)


def plan_fan_timer_action(
    state: State,
    operation: str,
    parameter: FanTimerParameter | None,
    *,
    option: str | None = None,
    value: object = None,
    unit: str | None = None,
    round_ties_up: bool = False,
) -> FanTimerPlan:
    """Build native service arguments or a read result after catalog revalidation."""
    if state.state in _UNAVAILABLE:
        raise ValueError("The target is currently unavailable.")
    if state.domain == TIMER:
        return _plan_timer(state, operation, value, unit, option)
    if state.domain != FAN:
        raise ValueError("This device is neither a fan nor a timer.")
    if operation in _FAN_SPEEDS:
        amount = _finite(value)
        if parameter is None or amount is None or option is not None:
            raise ValueError("A confirmed fan percentage is required.")
        if unit not in (None, "%", "percent"):
            raise ValueError("The fan setting requires a percentage.")
        target = amount
        current = None
        if operation != "set_fan_percentage":
            current = _percentage(state)
            if current is None or state.state != STATE_ON or amount <= 0:
                raise ValueError("A running fan and a positive percentage change are required.")
            target = current + amount if operation == "raise_fan_percentage" else current - amount
        applied = _nearest_fan_percentage(target, parameter.step, ties_up=round_ties_up)
        if current is not None and (
            (operation == "raise_fan_percentage" and applied < current)
            or (operation == "lower_fan_percentage" and applied > current)
        ):
            raise ValueError("The requested adjustment is too small for the fan's step.")
        return FanTimerPlan(SERVICE_SET_PERCENTAGE, ATTR_PERCENTAGE, amount, unit, applied)
    if operation == "set_fan_oscillation":
        if option not in ("on", "off") or value not in (None, option) or unit is not None:
            raise ValueError("Oscillation requires an explicit on or off selection.")
        return FanTimerPlan(SERVICE_OSCILLATE, ATTR_OSCILLATING, option, None, option, option == "on")
    if operation in (SERVICE_TURN_ON, SERVICE_TURN_OFF) and _no_argument(value, unit, option):
        return FanTimerPlan(operation, None)
    raise ValueError("This fan action does not accept the selected option or value.")


def _no_argument(value: object, unit: str | None, option: str | None) -> bool:
    return value is None and unit is None and option is None


def _plan_timer(
    state: State, operation: str, value: object, unit: str | None, option: str | None,
) -> FanTimerPlan:
    if state.state not in _TIMER_STATES:
        raise ValueError("The timer state is unavailable.")
    if operation == "start_timer":
        amount = _finite(value)
        if amount is None or option is not None:
            raise ValueError("A confirmed timer duration is required.")
        seconds = _timer_duration_seconds(amount, unit)
        return FanTimerPlan(SERVICE_START, TimerServiceArgument.DURATION, amount, unit, seconds)
    if not _no_argument(value, unit, option):
        raise ValueError("This timer action does not accept a duration.")
    if operation == "read_timer_remaining":
        remaining = timer_remaining(state)
        if remaining is None:
            raise ValueError("The remaining time is unavailable.")
        return FanTimerPlan(None, None, applied_value=remaining)
    if operation == "pause_timer" and state.state == STATUS_ACTIVE:
        return FanTimerPlan(SERVICE_PAUSE, None)
    if operation == "cancel_timer" and state.state in (STATUS_ACTIVE, STATUS_PAUSED):
        return FanTimerPlan(SERVICE_CANCEL, None)
    raise ValueError("This timer operation does not apply in its current state.")


def _timer_state_seconds(value: object) -> int | None:
    if isinstance(value, timedelta):
        return max(0, ceil(value.total_seconds()))
    if not isinstance(value, str):
        return None
    parts = value.split(":")
    if len(parts) != 3:
        return None
    try:
        hours, minutes, seconds = (int(part) for part in parts)
    except ValueError:
        return None
    if hours < 0 or not 0 <= minutes < 60 or not 0 <= seconds < 60:
        return None
    return hours * 3600 + minutes * 60 + seconds


def timer_remaining(state: State) -> int | None:
    """Read a live countdown or a paused duration from registered timer state."""
    if state.state == STATUS_IDLE:
        return 0
    if state.state == STATUS_PAUSED:
        return _timer_state_seconds(state.attributes.get(TimerEntityStateAttribute.REMAINING))
    if state.state != STATUS_ACTIVE:
        return None
    finish = state.attributes.get(TimerEntityStateAttribute.FINISHES_AT)
    if isinstance(finish, str):
        try:
            finish = datetime.fromisoformat(finish)
        except ValueError:
            return None
    if not isinstance(finish, datetime) or finish.tzinfo is None:
        return None
    return max(0, ceil((finish - datetime.now(UTC)).total_seconds()))


def observe_fan_timer_action(
    state: State | None, operation: str, applied_value: PlannedValue,
) -> tuple[PlannedValue, bool]:
    """Observe the expected state after the service responds."""
    if state is None or state.state in _UNAVAILABLE:
        return None, False
    if operation in _FAN_SPEEDS:
        percentage = _percentage(state)
        return percentage, (
            percentage is not None and isinstance(applied_value, (int, float))
            and (percentage == applied_value or (
                percentage > 0 and applied_value > 0 and abs(percentage - applied_value) <= 1
            ))
        )
    if operation == "set_fan_oscillation":
        raw = state.attributes.get(ATTR_OSCILLATING)
        observed = ("on" if raw else "off") if isinstance(raw, bool) else None
        return observed, observed is not None and observed == applied_value
    if operation == "start_timer":
        duration = _timer_state_seconds(state.attributes.get(TimerEntityStateAttribute.DURATION))
        return duration, duration is not None and duration == applied_value and state.state == STATUS_ACTIVE
    if operation == "read_timer_remaining":
        remaining = timer_remaining(state)
        return remaining, remaining is not None
    expected = {
        SERVICE_TURN_ON: STATE_ON, SERVICE_TURN_OFF: STATE_OFF,
        "pause_timer": STATUS_PAUSED, "cancel_timer": STATUS_IDLE,
    }.get(operation)
    return state.state, expected is not None and state.state == expected


def _spoken_duration(seconds: int, portuguese: bool) -> str:
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    names = ("hora", "minuto", "segundo") if portuguese else ("hour", "minute", "second")
    parts = [
        f"{value} {name}{'s' if value != 1 else ''}"
        for name, value in zip(names, (hours, minutes, seconds), strict=True) if value
    ]
    if not parts:
        return "0 segundos" if portuguese else "0 seconds"
    connector = " e " if portuguese else " and "
    return parts[0] if len(parts) == 1 else connector.join((", ".join(parts[:-1]), parts[-1]))


def timer_remaining_speech(name: str, remaining: int, language: str) -> str:
    """Say the remaining duration locally."""
    portuguese = language.lower().startswith("pt")
    duration = _spoken_duration(remaining, portuguese)
    if portuguese:
        if not remaining:
            return f"{name} está sem tempo restante."
        verb = "Resta" if remaining in (1, 60, 3600) else "Restam"
        return f"{verb} {duration} em {name}."
    return f"{name} has {duration} remaining."


def fan_timer_speech(
    name: str,
    operation: str,
    applied_value: PlannedValue,
    confirmed: bool,
    language: str,
) -> str:
    """Give a concise response reflecting the evidence returned by Home Assistant."""
    portuguese = language.lower().startswith("pt")
    if operation == "read_timer_remaining" and isinstance(applied_value, int):
        return timer_remaining_speech(name, applied_value, language)
    if not confirmed:
        return f"Enviei o comando para {name}." if portuguese else f"I sent the command to {name}."
    if operation == "start_timer" and isinstance(applied_value, int):
        duration = _spoken_duration(applied_value, portuguese)
        return f"Iniciei {name} por {duration}." if portuguese else f"Started {name} for {duration}."
    if operation in _FAN_SPEEDS and isinstance(applied_value, int):
        if applied_value == 0:
            return f"Desliguei {name}." if portuguese else f"I turned off {name}."
        return (
            f"Ajustei {name} para {applied_value} por cento." if portuguese
            else f"I set {name} to {applied_value} percent."
        )
    if operation == "set_fan_oscillation":
        if portuguese:
            return f"{'Ativei' if applied_value == 'on' else 'Desativei'} a oscilação de {name}."
        return f"I turned {'on' if applied_value == 'on' else 'off'} oscillation for {name}."
    localized = {
        SERVICE_TURN_ON: ("Liguei", "I turned on"),
        SERVICE_TURN_OFF: ("Desliguei", "I turned off"),
        "pause_timer": ("Pausei", "I paused"),
        "cancel_timer": ("Cancelei", "I canceled"),
    }
    verb = localized.get(operation)
    return f"{verb[not portuguese]} {name}." if verb else (
        f"Confirmei a ação em {name}." if portuguese else f"Action confirmed for {name}."
    )
