from __future__ import annotations

from collections.abc import Mapping


def relation(left: Mapping[str, int], right: Mapping[str, int]) -> str:
    """Return equal, after, before, or concurrent for two version vectors."""
    keys = left.keys() | right.keys()
    left_ge = all(left.get(key, 0) >= right.get(key, 0) for key in keys)
    right_ge = all(right.get(key, 0) >= left.get(key, 0) for key in keys)
    if left_ge and right_ge:
        return "equal"
    if left_ge:
        return "after"
    if right_ge:
        return "before"
    return "concurrent"
