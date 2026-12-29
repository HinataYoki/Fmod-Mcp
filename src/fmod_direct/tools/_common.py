# Derived from Daniel Hodgetts' Dans_Fmod_Studio_MCP v0.4.0 (Apache-2.0).
# Modified for FMOD Direct MCP: explicit client injection, local policies and Studio 2.04.
"""Shared JS-building helpers for tool modules (no tools registered here).

Kept out of the tools' individual files so every *list-style* command emits
the same capped, mapped result shape:
    [{guid, name, path}, ...]
instead of leaking raw ManagedObjects into JSON.stringify.
"""

from fmod_direct.constants import MAX_NAME_LENGTH, MAX_OBJECTS_READ, MAX_SOUNDS_READ
from fmod_direct.error_codes import ErrorCode, FmodMCPError


def check_name(name: str, *, path_segment: bool = True) -> None:
    """Reject invalid object names before Studio creates or moves anything."""
    if (
        not name
        or name.strip() != name
        or len(name) > MAX_NAME_LENGTH
        or any(ord(c) < 32 for c in name)
    ):
        raise FmodMCPError(
            ErrorCode.VALUE_OUT_OF_RANGE,
            f"Use a nonblank trimmed name, at most {MAX_NAME_LENGTH} characters",
        )
    if path_segment and ("/" in name or "\\" in name or name in (".", "..")):
        raise FmodMCPError(ErrorCode.INVALID_PARAMETER, "Use a single name, not a path")


def js_list(expr: str, cap: int = MAX_OBJECTS_READ) -> str:
    """Build a command body that maps an object-array expression to info dicts.

    `expr` must evaluate to an array of ManagedObjects (or undefined). Safe
    against a null from a broken call: the `|| []` guards it into an empty
    list, and the cap keeps a giant project from flooding the model's context.
    """
    cap = int(cap)
    return (
        f"var __a=({expr})||[];var __o=[];"
        f"for(var __i=0;__i<__a.length&&__i<{cap};__i++){{"
        f"__o.push({{guid:G(__a[__i]),name:N(__a[__i]),path:P(__a[__i])}});}}"
        f"return __o;"
    )


def js_info(expr: str) -> str:
    """Build a command body that returns the canonical info dict for one object."""
    return f"var __o=({expr});return {{guid:G(__o),name:N(__o),path:P(__o)}};"


# Max instruments reported per track/event listing — stricter than the generic
# object cap because a busy event can carry many sounds, and instrument
# payloads are heavier than bare object rows.
MAX_TRACK_LIST_SOUNDS = MAX_SOUNDS_READ
