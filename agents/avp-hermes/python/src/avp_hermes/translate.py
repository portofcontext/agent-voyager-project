"""Hermes post_api_request and post_tool_call payloads to Recorder inputs."""

import json
from typing import Any

from avp.recorder import Call, Image, Part, Reasoning, Recorder, Text, Usage


def parts(message: Any) -> list[Part]:
    result: list[Part] = []
    reasoning = getattr(message, "reasoning_content", None) or getattr(message, "reasoning", None)
    if reasoning:
        if not isinstance(reasoning, str):
            raise ValueError("Hermes returned unsupported non-text reasoning")
        result.append(Reasoning(text=reasoning))
    refusal = getattr(message, "refusal", None)
    if message.content:
        if not isinstance(message.content, str):
            raise ValueError("Hermes returned unsupported non-text content")
        result.append(Text(text=message.content, refusal=bool(refusal)))
    if refusal and refusal != message.content:
        result.append(Text(text=refusal, refusal=True))
    for call in message.tool_calls or []:
        args = call.function.arguments
        result.append(
            Call(
                id=call.id,
                name=call.function.name,
                arguments=json.loads(args) if isinstance(args, str) else args,
            )
        )
    return result


def usage(value: dict | None) -> Usage | None:
    if value is None:
        return None
    return Usage(
        prompt_tokens=value["prompt_tokens"],
        completion_tokens=value["output_tokens"],
        cached_tokens=value.get("cache_read_tokens"),
        cache_creation_input_tokens=value.get("cache_write_tokens"),
        reasoning_output_tokens=value.get("reasoning_tokens"),
    )


def content(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def mcp_images(result: Any, rec: Recorder) -> list[Image]:
    """Save original MCP image bytes without interpreting text as local file paths."""
    images = []
    for block in result.content:
        if block.type == "image":
            images.append(rec.image_base64(block.data, block.mimeType))
        elif block.type == "resource":
            resource = block.resource
            mime = getattr(resource, "mimeType", None)
            if mime and mime.startswith("image/") and getattr(resource, "blob", None):
                images.append(rec.image_base64(resource.blob, mime))
    return images
