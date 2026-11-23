"""Run-local selected capability state.

Pydantic AI may execute tools in a copied context. Replacing a ContextVar value
inside that child task does not flow back to the parent run. Each run therefore
receives its own mutable selection cell before task creation; child tool tasks
and per-step DynamicToolset evaluation share that cell by reference.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass


@dataclass
class Selection:
    """Mutable state shared only by tasks descended from one agent run."""

    tools: tuple[str, ...] = ()


_selection: ContextVar[Selection | None] = ContextVar(
    "droidpuppy_capability_selection", default=None
)


def begin_run() -> None:
    """Install a fresh selection cell for a new run context."""
    _selection.set(Selection())


def _current() -> Selection:
    current = _selection.get()
    if current is None:
        current = Selection()
        _selection.set(current)
    return current


def selected_tools() -> tuple[str, ...]:
    """Return tool names selected for the current execution context."""
    return _current().tools


def select_tools(tool_names: tuple[str, ...]) -> None:
    """Replace the current cell's bounded immutable tool list."""
    _current().tools = tuple(dict.fromkeys(tool_names))


def release_tools() -> None:
    """Remove all dynamically selected tools from the current cell."""
    _current().tools = ()
