"""Restricted, non-executable JSON paths shared by execution branches."""

import re

TOKEN = re.compile(r"\.([A-Za-z_][A-Za-z0-9_]*)|\[['\"]([^'\"]+)['\"]\]|\[(\d+)\]")
MISSING = object()


def resolve(value, path):
    if not path.startswith("$"):
        raise ValueError("path must start at $")
    position = 1
    for match in TOKEN.finditer(path, 1):
        if match.start() != position:
            raise ValueError("unsupported JSON path")
        key = int(match[3]) if match[3] is not None else match[1] or match[2]
        if value is not MISSING:
            if isinstance(value, dict) and isinstance(key, str):
                value = value.get(key, MISSING)
            elif isinstance(value, list) and isinstance(key, int) and key < len(value):
                value = value[key]
            else:
                value = MISSING
        position = match.end()
    if position != len(path):
        raise ValueError("unsupported JSON path")
    return value


def matches(value, predicate):
    observed = resolve(value, predicate.path)
    op, expected = predicate.operator, predicate.value
    if op == "exists":
        return observed is not MISSING
    if op == "absent":
        return observed is MISSING
    if observed is MISSING:
        return False
    if op == "eq":
        return observed == expected and isinstance(observed, bool) == isinstance(expected, bool)
    if op == "ne":
        return observed != expected or isinstance(observed, bool) != isinstance(expected, bool)
    if op in {"lt", "le", "gt", "ge"}:
        if type(observed) not in (int, float) or type(expected) not in (int, float):
            return False
        return {"lt": observed < expected, "le": observed <= expected,
                "gt": observed > expected, "ge": observed >= expected}[op]
    if op == "contains":
        try:
            return isinstance(observed, (list, str, dict)) and expected in observed
        except TypeError:
            return False
    if op == "in":
        return isinstance(expected, list) and observed in expected
    return False
