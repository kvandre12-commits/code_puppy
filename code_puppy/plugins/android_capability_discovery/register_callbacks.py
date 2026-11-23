"""Register the opt-in Android capability-discovery control surface."""

from __future__ import annotations

from typing import Any

from pydantic_ai import RunContext

from code_puppy.callbacks import register_callback

from .runtime import (
    DISCOVERY_TOOL,
    attach_dynamic_toolset,
    discover,
    enabled_for,
    end_run_state,
    filter_static_tools,
    start_run_state,
)


def register_discover_android_capability(agent: Any) -> None:
    @agent.tool
    async def discover_android_capability(
        context: RunContext,
        capability_id: str,
    ) -> dict[str, Any]:
        """Resolve one Android capability and bind only its real tools next step.

        Supported capability classes:
        - android.browser.open_url
        - android.browser.dom.read
        - android.browser.dom.act

        Pass ``release`` to remove the current dynamic tools. An unavailable
        provider returns ``UNAVAILABLE`` and binds nothing.
        """
        del context
        return discover(capability_id)


def register_tools_callback() -> list[dict[str, Any]]:
    return [
        {
            "name": DISCOVERY_TOOL,
            "register_func": register_discover_android_capability,
        }
    ]


def advertise_discovery_tool(agent_name: str | None = None) -> list[str]:
    return [DISCOVERY_TOOL] if enabled_for(agent_name) else []


register_callback("register_tools", register_tools_callback)
register_callback("register_agent_tools", advertise_discovery_tool)
register_callback("filter_agent_tools", filter_static_tools)
register_callback("wrap_pydantic_agent", attach_dynamic_toolset)
register_callback("agent_run_start", start_run_state)
register_callback("agent_run_end", end_run_state)
