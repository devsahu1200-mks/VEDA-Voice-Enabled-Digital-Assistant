"""Turns a tool function (name, type hints, docstring) into the JSON tool format used by OpenAI-style APIs."""

import inspect
import re
import typing

_JSON_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}


def tool_schema(fn) -> dict:
    sig = inspect.signature(fn)
    hints = typing.get_type_hints(fn)
    doc = inspect.getdoc(fn) or ""

    description = re.split(r"\n\s*Args:", doc)[0].strip().replace("\n", " ")
    arg_docs = {}
    if "Args:" in doc:
        for line in doc.split("Args:", 1)[1].splitlines():
            m = re.match(r"\s*(\w+):\s*(.+)", line)
            if m:
                arg_docs[m.group(1)] = m.group(2).strip()

    properties, required = {}, []
    for name, param in sig.parameters.items():
        properties[name] = {
            "type": _JSON_TYPES.get(hints.get(name, str), "string"),
            "description": arg_docs.get(name, name),
        }
        if param.default is inspect.Parameter.empty:
            required.append(name)

    return {
        "type": "function",
        "function": {
            "name": fn.__name__,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }
