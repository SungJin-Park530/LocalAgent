import json
import re
from collections.abc import Iterable
from typing import Any
from uuid import uuid4

from langchain_core.messages import AIMessage


_TOOL_CALL_TAG_RE = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL | re.IGNORECASE)
_FENCE_BLOCK_RE = re.compile(r"^[ \t]*```[^\n]*\n(.*?)^[ \t]*```[ \t]*$", re.MULTILINE | re.DOTALL)
_ALLOWED_PAYLOAD_KEYS = frozenset({"name", "arguments", "args", "parameters", "id", "type", "index"})
_ARG_KEYS = ("arguments", "args", "parameters")


def _normalize_triple_quoted_json(raw: str) -> str:
    """Convert Python-style triple-quoted strings inside JSON text into valid JSON strings."""
    out: list[str] = []
    in_string = False
    escaped = False
    index = 0
    length = len(raw)
    while index < length:
        char = raw[index]
        if in_string:
            out.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            index += 1
            continue

        if raw.startswith('"""', index):
            end = raw.find('"""', index + 3)
            if end == -1:
                out.append(raw[index:])
                break
            inner = raw[index + 3 : end]
            if inner.startswith("\r\n"):
                inner = inner[2:]
            elif inner.startswith("\n"):
                inner = inner[1:]
            out.append(json.dumps(inner))
            index = end + 3
            continue

        if char == '"':
            in_string = True
        out.append(char)
        index += 1
    return "".join(out)


def _parse_json_candidate(raw: str) -> Any | None:
    stripped = raw.strip()
    if not stripped:
        return None
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        if '"""' not in stripped:
            return None
    normalized = _normalize_triple_quoted_json(stripped)
    try:
        return json.loads(normalized)
    except json.JSONDecodeError:
        return None


def _scan_json_candidates(text: str) -> list[str]:
    """Extract balanced JSON object/array substrings while respecting quoted strings."""
    candidates: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        opening = text[index]
        if opening not in "{[":
            index += 1
            continue
        stack = [opening]
        in_string = False
        escaped = False
        cursor = index + 1
        matched = False
        while cursor < length:
            char = text[cursor]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
                cursor += 1
                continue
            if text.startswith('"""', cursor):
                end = text.find('"""', cursor + 3)
                if end == -1:
                    break
                cursor = end + 3
                continue
            if char == '"':
                in_string = True
                cursor += 1
                continue
            if char in "{[":
                stack.append(char)
                cursor += 1
                continue
            if char in "}]":
                expected = "}" if stack[-1] == "{" else "]"
                if char != expected:
                    break
                stack.pop()
                cursor += 1
                if not stack:
                    candidates.append(text[index:cursor])
                    index = cursor
                    matched = True
                    break
                continue
            cursor += 1
        if not matched:
            index += 1
    return candidates


def _parse_args(raw_args: Any) -> dict[str, Any] | None:
    if raw_args is None:
        return {}
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str):
        parsed = _parse_json_candidate(raw_args)
        return parsed if isinstance(parsed, dict) else None
    return None


def _to_tool_call(obj: Any, allowed: frozenset[str]) -> dict[str, Any] | None:
    if not isinstance(obj, dict):
        return None
    name = obj.get("name")
    if not isinstance(name, str) or name not in allowed:
        return None
    if not set(obj.keys()) <= _ALLOWED_PAYLOAD_KEYS:
        return None
    raw_args = next((obj[key] for key in _ARG_KEYS if key in obj), {})
    args = _parse_args(raw_args)
    if args is None:
        return None
    return {"name": name, "args": args, "id": str(uuid4())}


def _extract_from_segment(segment: str, allowed: frozenset[str]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for candidate in _scan_json_candidates(segment):
        parsed = _parse_json_candidate(candidate)
        if parsed is None:
            continue
        items = parsed if isinstance(parsed, list) else [parsed]
        for item in items:
            call = _to_tool_call(item, allowed)
            if call is not None:
                calls.append(call)
    return calls


def recover_tool_calls(response: AIMessage, allowed_tool_names: Iterable[str]) -> AIMessage:
    """Recover LangChain tool_calls when a model emits JSON tool calls as plain text."""
    if response.tool_calls or not isinstance(response.content, str):
        return response
    allowed = frozenset(allowed_tool_names)
    text = response.content.strip()
    if not allowed or not text:
        return response

    tag_segments = [match.group(1) for match in _TOOL_CALL_TAG_RE.finditer(text)]
    if tag_segments:
        recovered = [call for segment in tag_segments for call in _extract_from_segment(segment, allowed)]
        if recovered:
            return response.model_copy(update={"tool_calls": recovered})

    fence_segments = [match.group(1) for match in _FENCE_BLOCK_RE.finditer(text)]
    if fence_segments:
        recovered = [call for segment in fence_segments for call in _extract_from_segment(segment, allowed)]
        if recovered:
            return response.model_copy(update={"tool_calls": recovered})

    recovered = _extract_from_segment(text, allowed)
    if recovered:
        return response.model_copy(update={"tool_calls": recovered})
    return response
