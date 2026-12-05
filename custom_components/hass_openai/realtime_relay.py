"""Relay Realtime voice sessions and apply Home Assistant instructions."""

import asyncio
from hashlib import sha256
from hmac import compare_digest
import json
import logging
import re
from types import SimpleNamespace
from urllib.parse import urlencode

from aiohttp import WSMsgType, web
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import WebSocketException

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_API_KEY, CONF_DEVICE_ID, CONF_PROMPT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import TemplateError
from homeassistant.helpers import template

from .const import (
    CONF_BASE_URL,
    CONF_RELAY_TOKEN_HASH,
    DEFAULT_BASE_URL,
    DOMAIN,
    LOGGER,
    REALTIME_RELAY_PATH,
    REALTIME_RELAY_SUBENTRY_TYPE,
)
from .instructions import async_origin_instructions

_OPENAI_REALTIME_URL = "wss://api.openai.com/v1/realtime"
_REALTIME_MODEL = re.compile(r"gpt-realtime(?:-[a-z0-9][a-z0-9.-]{0,63})?")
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
            or (entry.data.get(CONF_BASE_URL) or DEFAULT_BASE_URL) != DEFAULT_BASE_URL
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

        model = request.query.get("model", "gpt-realtime")
        if not _REALTIME_MODEL.fullmatch(model):
            raise web.HTTPBadRequest(text="A GPT-Realtime model is required")
        echo = web.WebSocketResponse(
            timeout=_CLOSE_TIMEOUT,
            heartbeat=30,
            max_msg_size=_MAX_MESSAGE_SIZE,
            compress=False,
        )
        if not echo.can_prepare(request).ok:
            raise web.HTTPBadRequest(text="A WebSocket upgrade is required")

        options = subentry.data
        device_id = options.get(CONF_DEVICE_ID)
        general = options.get(CONF_PROMPT, "")
        if general:
            try:
                general = template.Template(general, self.hass).async_render(
                    {
                        "ha_name": self.hass.config.location_name,
                        "llm_context": SimpleNamespace(device_id=device_id),
                    },
                    parse_result=False,
                )
            except TemplateError:
                LOGGER.warning(
                    "Could not render Realtime instructions for relay %s", subentry_id
                )
                general = ""
        instructions = "\n\n".join(
            filter(
                None,
                (
                    general.strip(),
                    async_origin_instructions(self.hass, options, device_id),
                ),
            )
        )

        upstream_url = f"{_OPENAI_REALTIME_URL}?{urlencode({'model': model})}"
        upgraded = False
        try:
            async with _OpenAIConnection(
                upstream_url,
                additional_headers={
                    "Authorization": f"Bearer {entry.data[CONF_API_KEY]}"
                },
                proxy=None,
                logger=_UPSTREAM_LOGGER,
                open_timeout=_OPEN_TIMEOUT,
                close_timeout=_CLOSE_TIMEOUT,
                max_size=_MAX_MESSAGE_SIZE,
                compression=None,
            ) as upstream:
                await echo.prepare(request)
                upgraded = True
                await _async_bridge(echo, upstream, instructions)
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
    echo: web.WebSocketResponse, upstream: ClientConnection, instructions: str
) -> None:
    """Relay Echo messages in order, adding instructions to session updates."""
    prompt_applied = False
    async for message in echo:
        if message.type is WSMsgType.BINARY:
            await upstream.send(message.data)
        elif message.type is WSMsgType.TEXT:
            payload = message.data
            if instructions and '"session.update"' in payload:
                try:
                    event = json.loads(payload)
                except ValueError:
                    event = None
                if isinstance(event, dict) and event.get("type") == "session.update":
                    session = event.get("session")
                    if isinstance(session, dict) and (
                        not prompt_applied or "instructions" in session
                    ):
                        existing = session.get("instructions")
                        if existing is None or isinstance(existing, str):
                            session["instructions"] = "\n\n".join(
                                filter(None, (existing, instructions))
                            )
                            payload = json.dumps(event, ensure_ascii=False)
                            prompt_applied = True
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
    echo: web.WebSocketResponse, upstream: ClientConnection, instructions: str
) -> None:
    """Close both sides as soon as either side disconnects."""
    tasks = (
        asyncio.create_task(_async_forward_to_openai(echo, upstream, instructions)),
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
