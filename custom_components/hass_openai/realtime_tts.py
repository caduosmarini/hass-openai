"""Convert text to audio using OpenAI Realtime."""

from asyncio import get_running_loop, timeout_at
from base64 import b64decode
from binascii import Error as Base64Error
from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack
from io import BytesIO
from json import JSONDecodeError
from struct import pack
import wave

from openai import AsyncOpenAI, OpenAIError
from websockets.exceptions import WebSocketException

from homeassistant.exceptions import HomeAssistantError

_TIMEOUT = 60
_SAMPLE_RATE = 24000
_SAMPLE_WIDTH = 2

# Home Assistant accepts a streaming WAV whose final length is still unknown.
STREAMING_WAV_HEADER = pack(
    "<4sI4s4sIHHIIHH4sI",
    b"RIFF",
    0xFFFFFFFF,
    b"WAVE",
    b"fmt ",
    16,
    1,  # PCM
    1,  # Mono
    _SAMPLE_RATE,
    _SAMPLE_RATE * _SAMPLE_WIDTH,
    _SAMPLE_WIDTH,
    _SAMPLE_WIDTH * 8,
    b"data",
    0xFFFFFFFF,
)


async def async_synthesize_realtime(
    client: AsyncOpenAI,
    *,
    model: str,
    voice: str,
    text: str,
    instructions: str,
    speed: float,
) -> bytes:
    """Return a complete WAV after the provider finishes generating speech."""
    pcm = bytearray()
    async for chunk in async_stream_realtime(
        client, model=model, voice=voice, text=text, instructions=instructions, speed=speed
    ):
        pcm.extend(chunk)

    buffer = BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, _SAMPLE_WIDTH, _SAMPLE_RATE, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return buffer.getvalue()


async def async_stream_realtime(
    client: AsyncOpenAI,
    *,
    model: str,
    voice: str,
    text: str,
    instructions: str,
    speed: float,
) -> AsyncGenerator[bytes, None]:
    """Yield signed 16-bit mono PCM at 24 kHz as the provider generates it."""
    deadline = get_running_loop().time() + _TIMEOUT
    remainder = b""
    received_audio = False
    try:
        async with AsyncExitStack() as stack:
            async with timeout_at(deadline):
                connection = await stack.enter_async_context(
                    client.realtime.connect(model=model, max_retries=0)
                )
                await connection.session.update(
                    session={
                        "type": "realtime",
                        "instructions": instructions,
                        "output_modalities": ["audio"],
                        "audio": {
                            "input": {"turn_detection": None},
                            "output": {
                                "format": {"type": "audio/pcm", "rate": _SAMPLE_RATE},
                                "voice": voice,
                                "speed": speed,
                            },
                        },
                    }
                )

            events = aiter(connection)
            while True:
                # A timeout must only cancel provider I/O, not the consumer of a chunk.
                async with timeout_at(deadline):
                    event = await anext(events, None)
                if event is None:
                    raise HomeAssistantError(
                        "OpenAI Realtime closed before completing speech"
                    )
                if isinstance(event, dict):
                    # The SDK keeps unrecognized events as raw dictionaries.
                    continue
                if event.type == "session.updated":
                    async with timeout_at(deadline):
                        await connection.response.create(
                            response={
                                "conversation": "none",
                                "input": [
                                    {
                                        "type": "message",
                                        "role": "user",
                                        "content": [
                                            {"type": "input_text", "text": text}
                                        ],
                                    }
                                ],
                                "output_modalities": ["audio"],
                                "tools": [],
                                "tool_choice": "none",
                            }
                        )
                elif event.type == "response.output_audio.delta":
                    chunk = remainder + b64decode(event.delta, validate=True)
                    boundary = len(chunk) - len(chunk) % _SAMPLE_WIDTH
                    remainder = chunk[boundary:]
                    if boundary:
                        received_audio = True
                        yield chunk[:boundary]
                elif event.type == "response.done":
                    if event.response.status != "completed":
                        raise HomeAssistantError("OpenAI Realtime speech did not complete")
                    if not received_audio or remainder:
                        raise HomeAssistantError(
                            "OpenAI Realtime returned invalid speech audio"
                        )
                    return
                elif event.type == "error":
                    code = event.error.code or event.error.type
                    raise HomeAssistantError(f"OpenAI Realtime speech failed ({code})")
    except TimeoutError as exc:
        raise HomeAssistantError("OpenAI Realtime speech timed out") from exc
    except (OpenAIError, OSError, WebSocketException, Base64Error, JSONDecodeError) as exc:
        raise HomeAssistantError("Could not generate speech with OpenAI Realtime") from exc
