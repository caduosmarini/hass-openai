"""Relay Realtime voice sessions and apply Home Assistant instructions."""

import asyncio
from collections.abc import Callable, Mapping
from hashlib import sha256
from hmac import compare_digest
import json
import logging
from typing import Any
from urllib.parse import urlencode

from aiohttp import WSMsgType, web
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import WebSocketException

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CONF_CHAT_MODEL,
    CONF_RELAY_SESSION_OPTIONS,
    CONF_RELAY_TOKEN_HASH,
    DOMAIN,
    LOGGER,
    REALTIME_RELAY_INHERIT,
    REALTIME_RELAY_PATH,
    REALTIME_RELAY_SUBENTRY_TYPE,
)
from .providers import is_official_openai, resolve_provider_entry
from .realtime_settings import apply_realtime_session_options, is_realtime_model
from .relay_context import (
    DATA_ECHO_CONTEXT_ESTIMATES,
    EchoContextEstimate,
    async_relay_context,
)

_OPENAI_REALTIME_URL = "wss://api.openai.com/v1/realtime"
_MAX_MESSAGE_SIZE = 1024 * 1024
_OPEN_TIMEOUT = 8
_CLOSE_TIMEOUT = 2

# WebSocket debug logging includes the Authorization header and message bodies.
_UPSTREAM_LOGGER = logging.Logger(f"{__name__}.upstream", logging.WARNING)


class _OpenAIConnection(connect):
    """Connect to OpenAI without following redirects with the API key."""

    def process_redirect(self, exc: Exception) -> Exception:
        """Return the failed handshake without a new destination."""
        return exc


class RealtimeRelayView(HomeAssistantView):
    """Accept a paired Echo's Realtime WebSocket."""

    url = REALTIME_RELAY_PATH + "/{entry_id}/{subentry_id}"
    name = "api:hass_openai:realtime_relay"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        """Set up the relay endpoint."""
        self.hass = hass

    async def get(
        self, request: web.Request, entry_id: str, subentry_id: str
    ) -> web.StreamResponse:
        """Authenticate the Echo, open the provider session, and bridge it."""
        if not request.secure:
            raise web.HTTPForbidden(text="The Realtime relay requires HTTPS")

        scheme, _, credential = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not 32 <= len(credential) <= 256:
            raise web.HTTPUnauthorized()

        entry = self.hass.config_entries.async_get_entry(entry_id)
        if (
            entry is None
            or entry.domain != DOMAIN
            or entry.state is not ConfigEntryState.LOADED
        ):
            raise web.HTTPUnauthorized()
        subentry = entry.subentries.get(subentry_id)
        token_hash = subentry.data.get(CONF_RELAY_TOKEN_HASH) if subentry else None
        if (
            subentry is None
            or subentry.subentry_type != REALTIME_RELAY_SUBENTRY_TYPE
            or not token_hash
            or not compare_digest(token_hash, sha256(credential.encode()).hexdigest())
        ):
            raise web.HTTPUnauthorized()

        options = subentry.data
        try:
            provider_entry = resolve_provider_entry(self.hass, entry, options, "model")
        except HomeAssistantError:
            raise web.HTTPServiceUnavailable(
                text="The selected Realtime provider is unavailable"
            ) from None
        if not is_official_openai(provider_entry) or not (
            api_key := provider_entry.data.get(CONF_API_KEY)
        ):
            raise web.HTTPServiceUnavailable(
                text="The Realtime relay requires an OpenAI connection"
            )
        session_options = options.get(CONF_RELAY_SESSION_OPTIONS, {})
        configured_model = session_options.get(CONF_CHAT_MODEL)
        model = (
            configured_model
            if configured_model and configured_model != REALTIME_RELAY_INHERIT
            else request.query.get("model", "gpt-realtime")
        )
        if not is_realtime_model(model):
            raise web.HTTPBadRequest(text="A GPT-Realtime model is required")
        echo = web.WebSocketResponse(
            timeout=_CLOSE_TIMEOUT,
            heartbeat=30,
            max_msg_size=_MAX_MESSAGE_SIZE,
            compress=False,
        )
        if not echo.can_prepare(request).ok:
            raise web.HTTPBadRequest(text="A WebSocket upgrade is required")

        context = async_relay_context(self.hass, options, relay_id=subentry_id)

        echo_estimates = self.hass.data.setdefault(DATA_ECHO_CONTEXT_ESTIMATES, {})

        def remember_echo_context(estimate: EchoContextEstimate) -> None:
            echo_estimates[subentry_id] = estimate

        upstream_url = f"{_OPENAI_REALTIME_URL}?{urlencode({'model': model})}"
        upgraded = False
        try:
            async with _OpenAIConnection(
                upstream_url,
                additional_headers={"Authorization": f"Bearer {api_key}"},
                proxy=None,
                logger=_UPSTREAM_LOGGER,
                open_timeout=_OPEN_TIMEOUT,
                close_timeout=_CLOSE_TIMEOUT,
                max_size=_MAX_MESSAGE_SIZE,
                compression=None,
            ) as upstream:
                await echo.prepare(request)
                upgraded = True
                await _async_bridge(
                    echo,
                    upstream,
                    context.text,
                    session_options,
                    model,
                    remember_echo_context,
                )
        except (OSError, TimeoutError, WebSocketException) as err:
            LOGGER.warning("Realtime relay connection ended (%s)", type(err).__name__)
            if not upgraded:
                raise web.HTTPBadGateway(
                    text="Could not connect to OpenAI Realtime"
                ) from None
            await echo.close(code=1011)
        finally:
            if upgraded and not echo.closed:
                await echo.close()
        return echo


async def _async_forward_to_openai(
    echo: web.WebSocketResponse,
    upstream: ClientConnection,
    instructions: str,
    session_options: Mapping[str, Any],
    model: str,
    remember_echo_context: Callable[[EchoContextEstimate], None],
) -> None:
    """Relay Echo messages in order and apply the configured session settings."""
    prompt_applied = False
    options_applied = False
    startup_observed = False
    async for message in echo:
        if message.type is WSMsgType.BINARY:
            await upstream.send(message.data)
        elif message.type is WSMsgType.TEXT:
            payload = message.data
            if '"session.update"' in payload and (
                not startup_observed or instructions or session_options
            ):
                try:
                    event = json.loads(payload)
                except ValueError:
                    event = None
                if isinstance(event, dict) and event.get("type") == "session.update":
                    session = event.get("session")
                    if isinstance(session, dict):
                        changed = False
                        if not startup_observed:
                            remember_echo_context(EchoContextEstimate.from_session(session))
                            startup_observed = True
                        if session_options and not options_applied:
                            changed = apply_realtime_session_options(
                                session, session_options, model
                            )
                            options_applied = True
                        if instructions and (
                            not prompt_applied or "instructions" in session
                        ):
                            existing = session.get("instructions")
                            if existing is None or isinstance(existing, str):
                                session["instructions"] = "\n\n".join(
                                    filter(None, (existing, instructions))
                                )
                                prompt_applied = True
                                changed = True
                        if changed:
                            payload = json.dumps(event, ensure_ascii=False)
            await upstream.send(payload)


async def _async_forward_to_echo(
    upstream: ClientConnection, echo: web.WebSocketResponse
) -> None:
    """Relay provider events without changing their payloads."""
    async for message in upstream:
        if isinstance(message, str):
            await echo.send_str(message)
        else:
            await echo.send_bytes(message)


async def _async_bridge(
    echo: web.WebSocketResponse,
    upstream: ClientConnection,
    instructions: str,
    session_options: Mapping[str, Any],
    model: str,
    remember_echo_context: Callable[[EchoContextEstimate], None],
) -> None:
    """Close both sides as soon as either side disconnects."""
    tasks = (
        asyncio.create_task(
            _async_forward_to_openai(
                echo,
                upstream,
                instructions,
                session_options,
                model,
                remember_echo_context,
            )
        ),
        asyncio.create_task(_async_forward_to_echo(upstream, echo)),
    )
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
