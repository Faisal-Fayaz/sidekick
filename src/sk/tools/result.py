"""Carry a tool's outcome alongside its existing text interface."""

from __future__ import annotations


class ToolOutput(str):
    """Tool text with a known outcome, even when its contents resemble an error."""

    ok: bool

    def __new__(cls, text: str, *, ok: bool = True) -> ToolOutput:
        value = super().__new__(cls, text)
        value.ok = ok
        return value


def tool_succeeded(result: str) -> bool:
    if isinstance(result, ToolOutput):
        return result.ok
    # Older builtins and plugins signal failure with a leading diagnostic.
    return not result.startswith(
        ("Error:", "Error fetching:", "Blocked:", "Denied:", "Denied by ", "Stopped:")
    )
