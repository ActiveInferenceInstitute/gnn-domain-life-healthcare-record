"""Reversible path index for FHIR JSON, with exact number lexemes."""
import json
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Number:
    token: str

    def __post_init__(self):
        if not re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", self.token):
            raise ValueError("Invalid JSON number")


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate JSON object key")
        obj[key] = value
    return obj


def invalid_constant(value):
    raise ValueError(f"Invalid JSON constant {value}")


def load(text, *, preserve_numbers=False):
    numeric = {"parse_float": Number, "parse_int": Number} if preserve_numbers else {}
    return json.loads(text, object_pairs_hook=unique_object,
                      parse_constant=invalid_constant, **numeric)


def dump(value):
    if isinstance(value, Number):
        return value.token
    if isinstance(value, dict):
        return "{" + ",".join(json.dumps(k) + ":" + dump(v) for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ",".join(map(dump, value)) + "]"
    return json.dumps(value, ensure_ascii=True, allow_nan=False)


def pointer(path):
    return "".join("/" + str(part).replace("~", "~0").replace("/", "~1") for part in path)


def index(record):
    def visit(value, path):
        node = {"path": path, "pointer": pointer(path)}
        if isinstance(value, dict):
            yield node | {"kind": "object"}
            for key, item in value.items():
                yield from visit(item, [*path, key])
        elif isinstance(value, list):
            yield node | {"kind": "array"}
            for key, item in enumerate(value):
                yield from visit(item, [*path, key])
        elif isinstance(value, Number):
            yield node | {"kind": "number", "value": value.token}
        else:
            yield node | {"kind": "scalar", "value": value}
    return list(visit(record, []))


def restore(nodes):
    if not isinstance(nodes, list) or not nodes:
        raise ValueError("Expected a nonempty field index")
    values = {}
    for node in nodes:
        path = tuple(node["path"])
        kind = node["kind"]
        if (path in values or (not values and path)
                or any(type(p) not in {str, int} for p in path)
                or node["pointer"] != pointer(path)):
            raise ValueError("Invalid or repeated field path")
        if kind == "object":
            value = {}
        elif kind == "array":
            value = []
        elif kind == "number":
            value = Number(node["value"])
        elif kind == "scalar" and type(node["value"]) in {str, bool, type(None)}:
            value = node["value"]
        else:
            raise ValueError("Invalid field kind or value")
        if path:
            parent = values.get(path[:-1])
            key = path[-1]
            if isinstance(parent, dict) and type(key) is str:
                parent[key] = value
            elif isinstance(parent, list) and type(key) is int and key == len(parent):
                parent.append(value)
            else:
                raise ValueError("Invalid field parent or array index")
        values[path] = value
    return values[()]


def read_record(path):
    record = load(path.read_text(encoding="utf-8"), preserve_numbers=True)
    if not isinstance(record, dict) or not isinstance(record.get("resourceType"), str):
        raise ValueError("Expected a FHIR JSON resource or Bundle")
    return record
