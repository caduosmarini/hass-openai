"""Render spoken replies with a clock and no Home Assistant state access."""

from functools import lru_cache

from homeassistant.core import callback
from homeassistant.exceptions import TemplateError
from homeassistant.util import dt as dt_util
from jinja2 import StrictUndefined, Template, TemplateError as JinjaTemplateError
from jinja2.sandbox import ImmutableSandboxedEnvironment

_ENVIRONMENT = ImmutableSandboxedEnvironment(undefined=StrictUndefined)
_MAX_OUTPUT = 256 * 1024


@lru_cache(maxsize=128)
def _compile_route_reply(reply: str) -> Template:
    return _ENVIRONMENT.from_string(reply)


def validate_route_reply(reply: str) -> None:
    """Check the template without running it."""
    try:
        _compile_route_reply(reply)
    except JinjaTemplateError as err:
        raise ValueError(f"Modelo Jinja inválido: {err}") from err


@callback
def async_render_route_reply(reply: str, language: str) -> str:
    """Render the selected route's reply as speech text."""
    parts: list[str] = []
    length = 0
    try:
        for part in _compile_route_reply(reply).generate(now=dt_util.now, language=language):
            length += len(part)
            if length > _MAX_OUTPUT:
                raise TemplateError("The response template exceeded the maximum output size.")
            parts.append(part)
    except TemplateError:
        raise
    except Exception as err:
        raise TemplateError(err) from err

    result = "".join(parts).strip()
    if not result:
        raise TemplateError("The response template did not produce any text.")
    return result
