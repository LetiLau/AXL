"""
Automatic JSON Schema generator & safe async tool executor for commands.REGISTERED_TOOLS.
Converts Python callables into OpenAI-style and Anthropic-style tool definitions
without duplicating schemas by hand.
"""

import asyncio
import inspect
import json
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple, Union, get_args, get_origin, get_type_hints

logger = logging.getLogger("AXL-Brain-Tools")


def _unwrap_optional(annotation: Any) -> Any:
    """Unwraps Optional[T] / Union[T, None] to T."""
    origin = get_origin(annotation)
    if origin is Union:
        non_none = [a for a in get_args(annotation) if a is not type(None)]
        if len(non_none) == 1:
            return non_none[0]
    return annotation


def _python_type_to_json_schema(annotation: Any) -> Dict[str, Any]:
    """Maps Python type annotations to JSON Schema types."""
    ann = _unwrap_optional(annotation)
    origin = get_origin(ann)
    if origin in (list, List, tuple, set):
        args = get_args(ann)
        item_schema = _python_type_to_json_schema(args[0]) if args else {"type": "string"}
        return {"type": "array", "items": item_schema}
    if origin in (dict, Dict):
        return {"type": "object"}

    if ann is int:
        return {"type": "integer"}
    if ann is float:
        return {"type": "number"}
    if ann is bool:
        return {"type": "boolean"}
    if ann is str:
        return {"type": "string"}
    return {"type": "string"}


def _parse_docstring(doc: Optional[str]) -> Tuple[str, Dict[str, str]]:
    """Extracts summary description and Google-style `Args:` parameter descriptions."""
    if not doc:
        return "", {}
    lines = [ln.rstrip() for ln in doc.strip().splitlines()]
    summary_lines: List[str] = []
    arg_descs: Dict[str, str] = {}
    in_args = False
    current_arg: Optional[str] = None

    for line in lines:
        stripped = line.strip()
        if stripped.lower() in ("args:", "arguments:", "parameters:"):
            in_args = True
            current_arg = None
            continue
        if stripped.lower() in ("returns:", "return:", "raises:", "examples:", "note:", "notes:"):
            in_args = False
            current_arg = None
            continue

        if not in_args:
            if stripped:
                summary_lines.append(stripped)
        else:
            m = re.match(r"^([a-zA-Z_][a-zA-Z0-9_]*)\s*(?:\([^)]*\))?\s*:\s*(.*)$", stripped)
            if m:
                current_arg = m.group(1)
                arg_descs[current_arg] = m.group(2).strip()
            elif current_arg and stripped:
                arg_descs[current_arg] = (arg_descs[current_arg] + " " + stripped).strip()

    return " ".join(summary_lines).strip(), arg_descs


def callable_to_neutral_schema(func: Callable[..., Any]) -> Dict[str, Any]:
    """Builds a provider-neutral function schema from a Python callable."""
    sig = inspect.signature(func)
    try:
        hints = get_type_hints(func)
    except Exception:
        hints = {}

    summary, arg_descs = _parse_docstring(inspect.getdoc(func))
    properties: Dict[str, Any] = {}
    required: List[str] = []

    for name, param in sig.parameters.items():
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        ann = hints.get(name, str)
        prop = _python_type_to_json_schema(ann)
        if name in arg_descs and arg_descs[name]:
            prop["description"] = arg_descs[name]
        properties[name] = prop
        if param.default is inspect.Parameter.empty:
            required.append(name)

    return {
        "name": func.__name__,
        "description": summary or f"Execute {func.__name__}.",
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": required,
        },
    }


def to_openai_tools(callables: List[Callable[..., Any]]) -> List[Dict[str, Any]]:
    """Converts callables to OpenAI / Ollama / LM Studio `tools` format."""
    out: List[Dict[str, Any]] = []
    for fn in callables:
        schema = callable_to_neutral_schema(fn)
        out.append({
            "type": "function",
            "function": {
                "name": schema["name"],
                "description": schema["description"],
                "parameters": schema["parameters"],
            },
        })
    return out


def to_anthropic_tools(callables: List[Callable[..., Any]]) -> List[Dict[str, Any]]:
    """Converts callables to Anthropic Claude `tools` format."""
    out: List[Dict[str, Any]] = []
    for fn in callables:
        schema = callable_to_neutral_schema(fn)
        out.append({
            "name": schema["name"],
            "description": schema["description"],
            "input_schema": schema["parameters"],
        })
    return out


def _coerce_arg_value(val: Any, annotation: Any) -> Any:
    """Coerces stringified primitives often emitted by smaller local LLMs."""
    target = _unwrap_optional(annotation)
    if val is None:
        return None
    if target is int and isinstance(val, str):
        try:
            return int(float(val.strip()))
        except ValueError:
            return val
    if target is float and isinstance(val, str):
        try:
            return float(val.strip())
        except ValueError:
            return val
    if target is bool and isinstance(val, str):
        low = val.strip().lower()
        if low in ("true", "1", "yes", "on"):
            return True
        if low in ("false", "0", "no", "off"):
            return False
    return val


async def execute_tool_callable(
    func_map: Dict[str, Callable[..., Any]],
    name: str,
    raw_args: Any,
) -> str:
    """
    Safely parses arguments, coerces basic types for local models, and runs a
    synchronous command function in a worker thread (`asyncio.to_thread`).
    """
    func = func_map.get(name)
    if func is None:
        logger.error(f"[TOOL DISPATCH] Unknown tool requested: '{name}'")
        return f"Error: unknown tool '{name}'."

    if isinstance(raw_args, str):
        raw_str = raw_args.strip()
        if not raw_str:
            parsed_args: Dict[str, Any] = {}
        else:
            try:
                loaded = json.loads(raw_str)
                parsed_args = loaded if isinstance(loaded, dict) else {}
            except json.JSONDecodeError as exc:
                logger.warning(f"[TOOL DISPATCH] Invalid JSON args for '{name}': {exc}")
                return f"Error: invalid JSON arguments for '{name}': {exc}"
    elif isinstance(raw_args, dict):
        parsed_args = dict(raw_args)
    else:
        parsed_args = {}

    sig = inspect.signature(func)
    try:
        hints = get_type_hints(func)
    except Exception:
        hints = {}

    accepts_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
    clean_kwargs: Dict[str, Any] = {}
    for k, v in parsed_args.items():
        if k in sig.parameters or accepts_kwargs:
            clean_kwargs[k] = _coerce_arg_value(v, hints.get(k))

    try:
        logger.info(f"[TOOL DISPATCH] Executing '{name}' with args={clean_kwargs}")
        result = await asyncio.to_thread(func, **clean_kwargs)
        return str(result)
    except Exception as exc:
        logger.error(f"[TOOL DISPATCH] Tool '{name}' failed: {exc}", exc_info=True)
        return f"Error executing '{name}': {exc}"
