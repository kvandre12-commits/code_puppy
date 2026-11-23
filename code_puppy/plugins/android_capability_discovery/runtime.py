"""Opt-in just-in-time binding for resolved Android capability tools."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from pydantic_ai.toolsets import FunctionToolset

from .resolver import resolve_capability
from .state import begin_run, release_tools, select_tools, selected_tools

ENABLE_ENV = "DROIDPUPPY_JIT_CAPABILITIES"
AGENTS_ENV = "DROIDPUPPY_JIT_AGENTS"
DEFAULT_AGENTS = frozenset({"code-puppy"})
DISCOVERY_TOOL = "discover_android_capability"
TOOLSET_ID = "droidpuppy-resolved-capability"


def _truthy(value: str | None) -> bool:
    return bool(value and value.strip().lower() in {"1", "true", "yes", "on"})


def target_agents() -> frozenset[str]:
    """Return agent names opted into the experiment."""
    configured = os.getenv(AGENTS_ENV)
    if configured is None:
        return DEFAULT_AGENTS
    return frozenset(name.strip() for name in configured.split(",") if name.strip())


def enabled_for(agent_name: str | None) -> bool:
    """Return whether JIT capability binding is enabled for ``agent_name``."""
    return _truthy(os.getenv(ENABLE_ENV)) and bool(
        agent_name and agent_name in target_agents()
    )


def registered_tools() -> Mapping[str, Any]:
    """Return the host registry after plugin tools have been discovered."""
    from code_puppy.tools import TOOL_REGISTRY

    return TOOL_REGISTRY


def discover(
    capability_id: str,
    *,
    graph: dict[str, Any] | None = None,
    registry: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve and select one capability for the next model step.

    ``release`` clears the current selection. Failed resolution also clears it,
    preventing a stale capability from surviving an unavailable request.
    """
    normalized = capability_id.strip()
    if normalized in {"", "release", "none"}:
        release_tools()
        return {
            "status": "RELEASED",
            "capability_id": normalized or "release",
            "tools": [],
            "binding": "none",
        }

    if graph is None:
        from code_puppy.plugins.android_capability_graph_kit.tooling import (
            android_capability_graph,
        )

        graph = android_capability_graph(deep=False)
    registry = registry if registry is not None else registered_tools()
    result = resolve_capability(normalized, graph, registry.keys())
    if result["status"] == "RESOLVED":
        select_tools(tuple(result["tools"]))
        result["binding"] = "next_model_step"
    else:
        release_tools()
        result["binding"] = "none"
    return result


def build_resolved_toolset(
    registry: Mapping[str, Any] | None = None,
) -> FunctionToolset[Any]:
    """Build a FunctionToolset containing only the current selection."""
    registry = registry if registry is not None else registered_tools()
    toolset: FunctionToolset[Any] = FunctionToolset()
    for tool_name in selected_tools():
        register_func = registry.get(tool_name)
        if callable(register_func):
            register_func(toolset)
    return toolset


def filter_static_tools(
    agent_name: str | None, tool_names: list[str]
) -> list[str] | None:
    """Hide managed provider tools only when the opt-in experiment is active."""
    if not enabled_for(agent_name):
        return None
    return [
        tool_name
        for tool_name in tool_names
        if not tool_name.startswith(("android_", "droidpuppy_"))
    ]


def attach_dynamic_toolset(
    agent: Any,
    pydantic_agent: Any,
    *,
    kind: str = "main",
    **_: Any,
) -> None:
    """Attach the public per-step toolset callback without wrapping the agent."""
    agent_name = getattr(agent, "name", None)
    if kind != "main" or not enabled_for(agent_name):
        return

    @pydantic_agent.toolset(per_run_step=True, id=TOOLSET_ID)
    def resolved_toolset(_context: Any) -> FunctionToolset[Any]:
        return build_resolved_toolset()


def start_run_state(
    agent_name: str,
    *_: Any,
    **__: Any,
) -> None:
    """Give an opted-in run its own selection cell before task creation."""
    if enabled_for(agent_name):
        begin_run()


def end_run_state(
    agent_name: str,
    *_: Any,
    **__: Any,
) -> None:
    """Release temporary capability exposure when a run finishes."""
    if enabled_for(agent_name):
        release_tools()
