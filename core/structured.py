"""
Structured Output

JSON extraction, schema validation, and self-correcting retries for
providers without native function calling.
"""

import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Union

from .models import ResponseResult


JSON_INSTRUCTION = (
    "Respond with a single valid JSON object only. "
    "Do not include markdown fences, commentary, or trailing text."
)


@dataclass
class JsonResult:
    data: Any
    attempts: int
    valid: bool
    provider: str = ""
    model: str = ""
    response: Optional[ResponseResult] = None
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "data": self.data,
            "attempts": self.attempts,
            "valid": self.valid,
            "provider": self.provider,
            "model": self.model,
            "error": self.error,
        }


def _extract_json_candidates(text: str) -> List[str]:
    """Return candidate JSON substrings from raw model output."""
    stripped = text.strip()
    candidates = [stripped]

    # Remove markdown code fences
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        candidates.append(fence.group(1).strip())

    # Find outermost balanced object or array
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start != -1 and end > start:
            candidates.append(text[start : end + 1].strip())

    # De-duplicate while preserving order
    seen = set()
    unique = []
    for candidate in candidates:
        if candidate and candidate not in seen:
            seen.add(candidate)
            unique.append(candidate)
    return unique


def parse_json(text: str) -> Any:
    """Parse JSON from plain text or fenced/embedded JSON blocks."""
    if isinstance(text, (dict, list)):
        return text
    for candidate in _extract_json_candidates(str(text)):
        try:
            return json.loads(candidate)
        except (ValueError, TypeError):
            continue
    raise ValueError("Could not parse valid JSON from response")


def validate_schema(value: Any, schema: Dict[str, Any], path: str = "$") -> List[str]:
    """Validate a JSON value against a compact JSON-Schema subset.

    Supports: type, required, properties, enum, items, minimum, maximum,
    minLength, maxLength, minItems, maxItems.
    """
    errors: List[str] = []
    expected = schema.get("type")
    type_map = {
        "object": dict,
        "array": list,
        "string": str,
        "number": (int, float),
        "integer": int,
        "boolean": bool,
        "null": type(None),
    }
    if expected and expected in type_map:
        py_type = type_map[expected]
        if not isinstance(value, py_type) or (expected == "integer" and isinstance(value, bool)):
            return [f"{path}: expected type {expected}"]

    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: value not in enum {schema['enum']}")

    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}.{key}: required field missing")
        properties = schema.get("properties", {})
        for key, subschema in properties.items():
            if key in value:
                errors.extend(validate_schema(value[key], subschema, f"{path}.{key}"))
        if isinstance(schema.get("minProperties"), int) and len(value) < schema["minProperties"]:
            errors.append(f"{path}: fewer than {schema['minProperties']} properties")
    elif isinstance(value, list):
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for i, item in enumerate(value):
                errors.extend(validate_schema(item, item_schema, f"{path}[{i}]"))
        if isinstance(schema.get("minItems"), int) and len(value) < schema["minItems"]:
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        if isinstance(schema.get("maxItems"), int) and len(value) > schema["maxItems"]:
            errors.append(f"{path}: more than {schema['maxItems']} items")
    elif isinstance(value, str):
        if isinstance(schema.get("minLength"), int) and len(value) < schema["minLength"]:
            errors.append(f"{path}: shorter than {schema['minLength']} characters")
        if isinstance(schema.get("maxLength"), int) and len(value) > schema["maxLength"]:
            errors.append(f"{path}: longer than {schema['maxLength']} characters")
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: above maximum {schema['maximum']}")

    return errors


def _with_json_instruction(
    messages: Union[str, List[Dict[str, Any]]],
    instruction: str,
) -> List[Dict[str, Any]]:
    if isinstance(messages, str):
        history = [{"role": "user", "content": messages}]
    else:
        history = [dict(m) for m in messages]
    if history and history[0].get("role") == "system":
        history[0]["content"] = f"{history[0]['content']}\n\n{instruction}"
    else:
        history.insert(0, {"role": "system", "content": instruction})
    return history


async def chat_json(
    api: Any,
    messages: Union[str, List[Dict[str, Any]]],
    *,
    schema: Optional[Dict[str, Any]] = None,
    max_attempts: int = 3,
    instruction: str = JSON_INSTRUCTION,
    **kwargs: Any,
) -> JsonResult:
    """Request a JSON response and retry with validation feedback if invalid."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")

    instruction = instruction
    if schema:
        instruction += f" Conform to this JSON schema: {json.dumps(schema, ensure_ascii=False)}"

    history = _with_json_instruction(messages, instruction)
    last_error = "No response returned"
    last_result: Optional[ResponseResult] = None

    for attempt in range(max_attempts):
        result = await api.chat(history, **kwargs)
        last_result = result
        if not result.success:
            last_error = result.error or "Chat request failed"
            continue
        try:
            data = parse_json(result.content)
            if schema:
                errors = validate_schema(data, schema)
                if errors:
                    raise ValueError("; ".join(errors))
            return JsonResult(
                data=data,
                attempts=attempt + 1,
                valid=True,
                provider=result.provider,
                model=result.model,
                response=result,
            )
        except ValueError as exc:
            last_error = str(exc)
            history.append({"role": "assistant", "content": str(result.content)})
            history.append(
                {
                    "role": "user",
                    "content": f"Invalid JSON output: {last_error}. Return only corrected valid JSON.",
                }
            )

    return JsonResult(
        data=None,
        attempts=max_attempts,
        valid=False,
        provider=last_result.provider if last_result else "",
        model=last_result.model if last_result else "",
        response=last_result,
        error=last_error,
    )
