"""Convert one text message to WAV using OpenAI Realtime."""

from asyncio import timeout
from base64 import b64decode
from binascii import Error as Base64Error
from io import BytesIO
from json import JSONDecodeError
import wave

from openai import AsyncOpenAI, OpenAIError
from websockets.exceptions import WebSocketException

from homeassistant.exceptions import HomeAssistantError

_TIMEOUT = 60
_SAMPLE_RATE = 24000
_SAMPLE_WIDTH = 2


async def async_synthesize_realtime(
    client: AsyncOpenAI,
    *,
    model: str,
    voice: str,
    text: str,
    instructions: str,
    speed: float,
) -> bytes:
    """Generate speech in a fresh session that receives only text."""
    pcm = bytearray()
    try:
        async with (
            timeout(_TIMEOUT),
            client.realtime.connect(model=model, max_retries=0) as connection,
        ):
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

            async for event in connection:
                if isinstance(event, dict):
                    # The SDK keeps unrecognized events as raw dictionaries.
                    continue
                if event.type == "session.updated":
                    await connection.response.create(
                        response={
                            "conversation": "none",
                            "input": [
                                {
                                    "type": "message",
                                    "role": "user",
                                    "content": [{"type": "input_text", "text": text}],
                                }
                            ],
                            "output_modalities": ["audio"],
                            "tools": [],
                            "tool_choice": "none",
                        }
                    )
                elif event.type == "response.output_audio.delta":
                    pcm.extend(b64decode(event.delta, validate=True))
                elif event.type == "response.done":
                    if event.response.status != "completed":
                        raise HomeAssistantError("OpenAI Realtime speech did not complete")
                    break
                elif event.type == "error":
                    code = event.error.code or event.error.type
                    raise HomeAssistantError(f"OpenAI Realtime speech failed ({code})")
            else:
                raise HomeAssistantError("OpenAI Realtime closed before completing speech")
    except TimeoutError as exc:
        raise HomeAssistantError("OpenAI Realtime speech timed out") from exc
    except (OpenAIError, OSError, WebSocketException, Base64Error, JSONDecodeError) as exc:
        raise HomeAssistantError("Could not generate speech with OpenAI Realtime") from exc

    if not pcm or len(pcm) % _SAMPLE_WIDTH:
        raise HomeAssistantError("OpenAI Realtime returned invalid speech audio")

    buffer = BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, _SAMPLE_WIDTH, _SAMPLE_RATE, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return buffer.getvalue()
