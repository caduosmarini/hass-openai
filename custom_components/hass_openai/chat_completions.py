"""Adapt Chat Completions providers to the Home Assistant conversation log."""

from base64 import b64encode
from collections.abc import AsyncGenerator, AsyncIterable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
import json
from mimetypes import guess_file_type
from pathlib import Path
from typing import Any

import openai
from openai.types.chat import ChatCompletionChunk

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import llm
from homeassistant.helpers.json import json_dumps

from .providers import is_deepseek

_VISION_MODELS = frozenset(("deepseek-flash", "deepseek-v4-flash-vision-exp"))
_VISION_MIME_TYPES = frozenset(("image/jpeg", "image/png", "image/gif", "image/webp"))
_MAX_IMAGE_BYTES = 32 * 1024 * 1024
_MAX_INLINE_REQUEST_BYTES = 48 * 1024 * 1024
_MAX_IMAGES = 600


def supports_chat_attachments(provider: ConfigEntry, model: str) -> bool:
    """Check whether a known Chat Completions model accepts vision input."""
    return is_deepseek(provider) and model in _VISION_MODELS


def _image_parts(
    files: Sequence[tuple[Path, str | None]],
) -> list[dict[str, Any]]:
    """Encode supported local files while checking the DeepSeek inline limits."""
    if len(files) > _MAX_IMAGES:
        raise HomeAssistantError(f"DeepSeek aceita até {_MAX_IMAGES} imagens por pedido.")
    parts = []
    encoded_size = 0
    for path, mime_type in files:
        if mime_type is None:
            mime_type = guess_file_type(path)[0]
        if mime_type not in _VISION_MIME_TYPES:
            raise HomeAssistantError("Use imagens JPEG, PNG, GIF ou WebP com o DeepSeek.")
        try:
            with path.open("rb") as image:
                raw = image.read(_MAX_IMAGE_BYTES + 1)
        except OSError as err:
            raise HomeAssistantError("Não foi possível abrir a imagem anexada.") from err
        if not raw or len(raw) > _MAX_IMAGE_BYTES:
            raise HomeAssistantError("Cada imagem anexada deve ocupar até 32 MiB e ter conteúdo.")
        encoded = b64encode(raw).decode("ascii")
        data_url = f"data:{mime_type};base64,{encoded}"
        encoded_size += len(data_url)
        if encoded_size >= _MAX_INLINE_REQUEST_BYTES:
            raise HomeAssistantError("As imagens anexadas excedem o limite de 48 MiB do pedido.")
        parts.append({"type": "image_url", "image_url": {"url": data_url}})
    return parts


@dataclass(frozen=True, slots=True, repr=False)
class _Reasoning:
    """Provider-private reasoning to replay during DeepSeek tool use."""

    connection: tuple[str, str]
    text: str


@dataclass(slots=True)
class _ToolCall:
    """Accumulate the pieces of one streamed function call."""

    call_id: str = ""
    name: str = ""
    arguments: list[str] = field(default_factory=list)

    def as_input(self) -> llm.ToolInput:
        if not self.call_id or not self.name:
            raise HomeAssistantError("The provider returned an incomplete tool call")
        try:
            arguments = json.loads("".join(self.arguments) or "{}")
        except json.JSONDecodeError as err:
            raise HomeAssistantError("The provider returned invalid tool arguments") from err
        if not isinstance(arguments, dict):
            raise HomeAssistantError("The provider returned invalid tool arguments")
        return llm.ToolInput(id=self.call_id, tool_name=self.name, tool_args=arguments)


def _messages(
    content: Iterable[conversation.Content], reasoning_connection: tuple[str, str] | None
) -> list[dict[str, Any]]:
    """Translate Home Assistant's text and function call history."""
    messages: list[dict[str, Any]] = []
    expected_results: set[str] = set()
    for item in content:
        if isinstance(item, conversation.ToolResultContent):
            if item.tool_call_id in expected_results:
                expected_results.remove(item.tool_call_id)
                messages.append({
                    "role": "tool",
                    "tool_call_id": item.tool_call_id,
                    "content": json_dumps({"data": item.result.data, "error": item.result.error}),
                })
        elif isinstance(item, conversation.AssistantContent):
            calls = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.tool_name, "arguments": json_dumps(call.tool_args)},
                }
                for call in item.tool_calls or ()
                if not call.external
            ]
            if item.content is None and not calls:
                continue
            assistant_message: dict[str, Any] = {"role": "assistant", "content": item.content}
            if calls:
                assistant_message["tool_calls"] = calls
                expected_results.update(call["id"] for call in calls)
            if reasoning_connection is not None:
                native = item.native
                assistant_message["reasoning_content"] = (
                    native.text
                    if isinstance(native, _Reasoning) and native.connection == reasoning_connection
                    else ""
                )
            messages.append(assistant_message)
        elif item.content:
            messages.append({"role": item.role, "content": item.content})
    return messages


async def _stream_deltas(
    stream: AsyncIterable[ChatCompletionChunk],
    chat_log: conversation.ChatLog,
    reasoning_connection: tuple[str, str] | None,
) -> AsyncGenerator[conversation.AssistantContentDeltaDict]:
    """Yield text as it arrives and validate complete tool calls before use."""
    tool_calls: dict[int, _ToolCall] = {}
    reasoning: list[str] = []
    received_text = False
    finish_reason = None
    yield {"role": "assistant"}
    async for chunk in stream:
        if chunk.usage:
            chat_log.async_trace({
                "stats": {
                    "input_tokens": chunk.usage.prompt_tokens,
                    "output_tokens": chunk.usage.completion_tokens,
                }
            })
        if not chunk.choices:
            continue
        choice = chunk.choices[0]
        delta = choice.delta
        if reasoning_connection is not None and (thinking := getattr(delta, "reasoning_content", None)):
            reasoning.append(thinking)
        if delta.content is not None:
            received_text = True
            yield {"content": delta.content}
        for part in delta.tool_calls or ():
            call = tool_calls.setdefault(part.index, _ToolCall())
            if part.id:
                call.call_id = part.id
            if part.function:
                if part.function.name:
                    call.name = part.function.name
                if part.function.arguments:
                    call.arguments.append(part.function.arguments)
        if choice.finish_reason:
            finish_reason = choice.finish_reason

    if finish_reason not in ("stop", "tool_calls"):
        raise HomeAssistantError(f"Provider response incomplete: {finish_reason or 'stream interrupted'}")
    if tool_calls and finish_reason != "tool_calls":
        raise HomeAssistantError("The provider stopped before completing its tool calls")
    if finish_reason == "tool_calls" and not tool_calls:
        raise HomeAssistantError("The provider did not send its tool calls")
    if reasoning and reasoning_connection is not None:
        yield {"native": _Reasoning(reasoning_connection, "".join(reasoning))}
    if tool_calls:
        yield {"tool_calls": [tool_calls[index].as_input() for index in sorted(tool_calls)]}
    elif not received_text:
        yield {"content": ""}


async def async_chat_completions(
    client: openai.AsyncOpenAI,
    chat_log: conversation.ChatLog,
    agent_id: str,
    content: Sequence[conversation.Content],
    *,
    deepseek: bool,
    provider_id: str,
    model: str,
    tools: Sequence[Mapping[str, Any]],
    max_tokens: int,
    max_iterations: int,
    temperature: float,
    top_p: float,
    reasoning_effort: str,
    origin_instructions: str,
    structure: Mapping[str, Any] | None = None,
    images: Sequence[tuple[Path, str | None]] = (),
) -> None:
    """Run streaming Chat Completions and execute tools through Home Assistant."""
    thinking = deepseek and reasoning_effort != "none"
    reasoning_connection = (provider_id, model) if thinking else None
    messages = _messages(content, reasoning_connection)
    if images:
        # The caller only passes attachments belonging to this turn's user item.
        parts = await chat_log.hass.async_add_executor_job(_image_parts, images)
        if content and content[-1].role == "user" and content[-1].content:
            messages[-1]["content"] = [{"type": "text", "text": messages[-1]["content"]}, *parts]
        else:
            messages.append({"role": "user", "content": parts})
    extra_instructions = []
    if origin_instructions:
        extra_instructions.append(origin_instructions)
    if structure is not None:
        extra_instructions.append(
            "Respond with a single JSON object that matches this JSON schema:\n"
            + json_dumps(structure)
        )
    if extra_instructions:
        if messages and messages[0]["role"] == "system":
            messages[0]["content"] = "\n\n".join([messages[0]["content"], *extra_instructions])
        else:
            messages.insert(0, {"role": "system", "content": "\n\n".join(extra_instructions)})
    request: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "stream": True,
    }
    if not thinking:
        request.update(temperature=temperature, top_p=top_p)
    if deepseek:
        request["extra_body"] = {"thinking": {"type": "enabled" if thinking else "disabled"}}
        if thinking:
            request["reasoning_effort"] = (
                "low" if reasoning_effort in ("minimal", "low")
                else "max" if reasoning_effort in ("max", "ultra") else "high"
            )
    if tools:
        request["tools"] = [
            {"type": "function", "function": {k: v for k, v in tool.items() if k not in ("type", "strict")}}
            for tool in tools
        ]
    if structure is not None:
        request["response_format"] = {"type": "json_object"}

    for _ in range(max_iterations):
        try:
            stream = await client.chat.completions.create(**request)
            async with stream:
                added = [
                    item
                    async for item in chat_log.async_add_delta_content_stream(
                        agent_id, _stream_deltas(stream, chat_log, reasoning_connection)
                    )
                ]
        except openai.OpenAIError as err:
            raise HomeAssistantError(f"Error calling the Chat Completions provider ({type(err).__name__})") from err

        if not chat_log.unresponded_tool_results:
            return
        messages.extend(_messages(added, reasoning_connection))
    raise HomeAssistantError("The provider reached the limit of tool iterations")
