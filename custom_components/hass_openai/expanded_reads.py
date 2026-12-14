"""Describe on/off controls and read state queries without dispatching a service."""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_UNIT_OF_MEASUREMENT,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, State

TOGGLE_DOMAINS = ("switch", "input_boolean")
SENSOR_DOMAINS = ("sensor", "binary_sensor")
READ_DOMAINS = (*TOGGLE_DOMAINS, *SENSOR_DOMAINS)
_STATE_READ_DOMAINS = (*READ_DOMAINS, "number", "input_number")
_BINARY_DOMAINS = (*TOGGLE_DOMAINS, "binary_sensor")
_VALID_BINARY_STATES = (STATE_ON, STATE_OFF)
_UNAVAILABLE_STATES = ("", STATE_UNKNOWN, STATE_UNAVAILABLE)
_DECIMAL = re.compile(r"[+-]?\d+\.\d+")
_SPOKEN_UNITS = {
    "%": ("por cento", "percent"),
    "°C": ("graus Celsius", "degrees Celsius"),
    "°F": ("graus Fahrenheit", "degrees Fahrenheit"),
    "K": ("kelvin", "kelvin"),
}

# Each entry keeps Home Assistant's on/off semantics in Portuguese and English.
_BINARY_MEANING = {
    "battery": (("bateria fraca", "bateria normal"), ("low battery", "normal battery level")),
    "battery_charging": (("bateria carregando", "bateria sem carregar"), ("charging", "not charging")),
    "connectivity": (("conexão ativa", "conexão inativa"), ("connected", "disconnected")),
    "door": (("porta aberta", "porta fechada"), ("door open", "door closed")),
    "garage_door": (("portão aberto", "portão fechado"), ("garage door open", "garage door closed")),
    "gas": (("gás detectado", "nenhum gás detectado"), ("gas detected", "no gas detected")),
    "lock": (("fechadura destrancada", "fechadura trancada"), ("unlocked", "locked")),
    "moisture": (("umidade detectada", "nenhuma umidade detectada"), ("wet", "dry")),
    "motion": (("movimento detectado", "nenhum movimento detectado"), ("motion detected", "no motion detected")),
    "occupancy": (("local ocupado", "local desocupado"), ("occupied", "unoccupied")),
    "opening": (("abertura detectada", "abertura fechada"), ("open", "closed")),
    "power": (("energia detectada", "nenhuma energia detectada"), ("power detected", "no power detected")),
    "presence": (("presença detectada", "nenhuma presença detectada"), ("present", "not present")),
    "problem": (("problema detectado", "nenhum problema detectado"), ("problem detected", "no problem detected")),
    "smoke": (("fumaça detectada", "nenhuma fumaça detectada"), ("smoke detected", "no smoke detected")),
    "window": (("janela aberta", "janela fechada"), ("window open", "window closed")),
}
_GENERIC_BINARY_MEANING = (("ativo", "inativo"), ("active", "inactive"))
_TOGGLE_MEANING = (("ligado", "desligado"), ("on", "off"))


@dataclass(frozen=True, slots=True)
class EntityReading:
    """Observed state and device metadata for a local response."""

    value: str
    unit: str | None
    speech: str
    device_class: str | None = None


def _is_available(state: State) -> bool:
    return (
        state.domain in _STATE_READ_DOMAINS
        and state.state.strip() not in _UNAVAILABLE_STATES
        and (state.domain not in _BINARY_DOMAINS or state.state in _VALID_BINARY_STATES)
    )


def read_control_actions(
    hass: HomeAssistant, state: State, capabilities: Mapping[str, object],
) -> list[str]:
    """Offer reads independently of registered on/off services."""
    if state.domain not in READ_DOMAINS or not _is_available(state):
        return []
    actions = ["read_state"]
    if state.domain in TOGGLE_DOMAINS:
        actions.extend(
            service for service in (SERVICE_TURN_ON, SERVICE_TURN_OFF)
            if hass.services.has_service(state.domain, service)
        )
    return actions


def _attribute_text(
    state: State, key: str, capabilities: Mapping[str, object] | None,
) -> str | None:
    value = state.attributes.get(key)
    if value is None and capabilities:
        value = capabilities.get(key)
    return value.strip() or None if isinstance(value, str) else None


def read_entity_state(
    state: State, language: str, *, capabilities: Mapping[str, object] | None = None,
) -> EntityReading | None:
    """Speak a readable entity's live state without writing to Home Assistant."""
    if not _is_available(state):
        return None
    portuguese = language.casefold().replace("_", "-").partition("-")[0] == "pt"
    locale = 0 if portuguese else 1
    device_class = _attribute_text(state, ATTR_DEVICE_CLASS, capabilities)
    value = state.state
    if state.domain in _BINARY_DOMAINS:
        translations = (
            _TOGGLE_MEANING if state.domain in TOGGLE_DOMAINS
            else _BINARY_MEANING.get(device_class or "", _GENERIC_BINARY_MEANING)
        )
        meaning = translations[locale][0 if value == STATE_ON else 1]
        if state.domain in TOGGLE_DOMAINS:
            speech = (
                f"O controle {state.name} está {meaning}."
                if portuguese else f"{state.name} is {meaning}."
            )
        else:
            verb = "indica" if portuguese else "reports"
            speech = f"{state.name} {verb} {meaning}."
        return EntityReading(value, None, speech, device_class)

    unit = _attribute_text(state, ATTR_UNIT_OF_MEASUREMENT, capabilities)
    displayed = value.replace(".", ",") if portuguese and _DECIMAL.fullmatch(value) else value
    if unit:
        displayed = f"{displayed} {_SPOKEN_UNITS.get(unit, (unit, unit))[locale]}"
    verb = "indica" if portuguese else "reports"
    return EntityReading(value, unit, f"{state.name} {verb} {displayed}.", device_class)
