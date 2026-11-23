from __future__ import annotations

import asyncio
from types import SimpleNamespace

from pydantic_ai import Agent
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel

from code_puppy.plugins.android_capability_discovery import (
    register_callbacks,
    resolver,
    runtime,
    state,
)


def graph_record(
    capability_id: str,
    *,
    availability: str = "ready",
    tools: list[str] | None = None,
    blockers: list[str] | None = None,
) -> dict[str, object]:
    return {
        "capabilities": [
            {
                "capability_id": capability_id,
                "preferred_surface": "browser_dom",
                "availability": availability,
                "verification": "observed",
                "score": 0.9 if availability == "ready" else 0.0,
                "tools": tools or [],
                "blockers": blockers or [],
            }
        ]
    }


def register_example(toolset) -> None:
    @toolset.tool
    async def example(context, value: str = "x") -> str:
        del context
        return value


def test_resolver_preserves_semantics_and_registry_boundary():
    graph = graph_record(
        "android.browser.dom.read",
        tools=[
            "android_browser_read_page",
            "android_browser_get_html",
            "browser_find_by_role",
        ],
    )

    result = resolver.resolve_capability(
        "android.browser.dom.read",
        graph,
        available_tools={
            "android_browser_read_page",
            "android_browser_get_html",
            "browser_find_by_role",
        },
    )

    assert result["status"] == "RESOLVED"
    assert result["tools"] == [
        "android_browser_read_page",
        "android_browser_get_html",
    ]
    assert "browser_find_by_role" not in result["tools"]


def test_resolver_returns_unavailable_for_blocked_provider():
    graph = graph_record(
        "android.browser.dom.act",
        availability="blocked",
        blockers=["pairing_required"],
    )

    result = resolver.resolve_capability(
        "android.browser.dom.act",
        graph,
        available_tools=resolver.MANAGED_TOOLS,
    )

    assert result == {
        "status": "UNAVAILABLE",
        "capability_id": "android.browser.dom.act",
        "tools": [],
        "reason": "provider_blocked",
        "blockers": ["pairing_required"],
        "surface": "browser_dom",
    }


def test_unknown_capability_is_honestly_unavailable():
    result = resolver.resolve_capability(
        "android.browser.find_by_role",
        {"capabilities": []},
        available_tools=resolver.MANAGED_TOOLS,
    )

    assert result["status"] == "UNAVAILABLE"
    assert result["reason"] == "unknown_capability"
    assert "android.browser.dom.read" in result["known_capabilities"]


def test_discovery_selects_only_resolved_tools_and_release_clears_them():
    state.release_tools()
    graph = graph_record(
        "android.browser.open_url",
        tools=["android_browser_open_url", "android_open"],
    )
    registry = {
        "android_browser_open_url": object(),
        "android_open": object(),
    }

    result = runtime.discover(
        "android.browser.open_url", graph=graph, registry=registry
    )

    assert result["status"] == "RESOLVED"
    assert result["binding"] == "next_model_step"
    assert state.selected_tools() == (
        "android_browser_open_url",
        "android_open",
    )

    released = runtime.discover("release", graph=graph, registry=registry)

    assert released["status"] == "RELEASED"
    assert state.selected_tools() == ()


def test_failed_discovery_clears_stale_selection():
    state.select_tools(("android_browser_open_url",))

    result = runtime.discover(
        "android.browser.dom.read",
        graph=graph_record(
            "android.browser.dom.read",
            availability="blocked",
            blockers=["cdp_not_ready"],
        ),
        registry={"android_browser_read_page": object()},
    )

    assert result["status"] == "UNAVAILABLE"
    assert state.selected_tools() == ()


def test_feature_is_default_off_and_agent_scoped(monkeypatch):
    monkeypatch.delenv(runtime.ENABLE_ENV, raising=False)
    assert runtime.enabled_for("code-puppy") is False

    monkeypatch.setenv(runtime.ENABLE_ENV, "1")
    assert runtime.enabled_for("code-puppy") is True
    assert runtime.enabled_for("planning-agent") is False

    monkeypatch.setenv(runtime.AGENTS_ENV, "planning-agent, field-agent")
    assert runtime.enabled_for("code-puppy") is False
    assert runtime.enabled_for("planning-agent") is True


def test_opt_in_filter_replaces_android_tool_soup_with_discovery(monkeypatch):
    monkeypatch.setenv(runtime.ENABLE_ENV, "1")
    tools = [
        "read_file",
        "android_capability_graph",
        "android_browser_open_url",
        "droidpuppy_doctor",
        runtime.DISCOVERY_TOOL,
    ]

    filtered = runtime.filter_static_tools("code-puppy", tools)

    assert filtered == ["read_file", runtime.DISCOVERY_TOOL]
    assert runtime.filter_static_tools("planning-agent", tools) is None


def test_dynamic_toolset_changes_model_visible_surface_per_run_step(monkeypatch):
    monkeypatch.setenv(runtime.ENABLE_ENV, "1")
    monkeypatch.setattr(
        runtime, "registered_tools", lambda: {"example": register_example}
    )
    model = TestModel(call_tools=[])
    pydantic_agent = Agent(model)
    host_agent = SimpleNamespace(name="code-puppy")
    runtime.attach_dynamic_toolset(host_agent, pydantic_agent)

    state.select_tools(("example",))
    pydantic_agent.run_sync("selected")
    selected_names = {
        tool.name for tool in model.last_model_request_parameters.function_tools
    }

    state.release_tools()
    pydantic_agent.run_sync("released")
    released_names = {
        tool.name for tool in model.last_model_request_parameters.function_tools
    }

    assert selected_names == {"example"}
    assert released_names == set()


def test_build_resolved_toolset_skips_unregistered_selection():
    state.select_tools(("example", "missing"))

    toolset = runtime.build_resolved_toolset({"example": register_example})

    assert set(toolset.tools) == {"example"}


def test_discovery_binds_tool_on_next_step_of_same_run(monkeypatch):
    monkeypatch.setenv(runtime.ENABLE_ENV, "1")
    monkeypatch.setattr(
        runtime, "registered_tools", lambda: {"example": register_example}
    )

    def fake_discover(capability_id: str) -> dict[str, object]:
        if capability_id == "release":
            state.release_tools()
            return {"status": "RELEASED", "tools": []}
        state.select_tools(("example",))
        return {"status": "RESOLVED", "tools": ["example"]}

    monkeypatch.setattr(register_callbacks, "discover", fake_discover)
    visible_surfaces: list[set[str]] = []

    def scripted_model(_messages, info):
        visible_surfaces.append({tool.name for tool in info.function_tools})
        if len(visible_surfaces) == 1:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        runtime.DISCOVERY_TOOL,
                        {"capability_id": "android.browser.open_url"},
                    )
                ]
            )
        if len(visible_surfaces) == 2:
            return ModelResponse(parts=[ToolCallPart("example", {"value": "bound"})])
        if len(visible_surfaces) == 3:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        runtime.DISCOVERY_TOOL,
                        {"capability_id": "release"},
                    )
                ]
            )
        return ModelResponse(parts=[TextPart("done")])

    pydantic_agent = Agent(FunctionModel(scripted_model))
    register_callbacks.register_discover_android_capability(pydantic_agent)
    runtime.attach_dynamic_toolset(SimpleNamespace(name="code-puppy"), pydantic_agent)
    state.begin_run()

    result = pydantic_agent.run_sync("discover, then use the capability")

    assert result.output == "done"
    assert visible_surfaces == [
        {runtime.DISCOVERY_TOOL},
        {runtime.DISCOVERY_TOOL, "example"},
        {runtime.DISCOVERY_TOOL, "example"},
        {runtime.DISCOVERY_TOOL},
    ]


async def test_concurrent_runs_keep_separate_selection_cells():
    async def worker(tool_name: str) -> tuple[str, ...]:
        state.begin_run()
        state.select_tools((tool_name,))
        await asyncio.sleep(0)
        return state.selected_tools()

    first, second = await asyncio.gather(worker("first"), worker("second"))

    assert first == ("first",)
    assert second == ("second",)


def test_run_boundaries_isolate_then_release_selected_tools(monkeypatch):
    monkeypatch.setenv(runtime.ENABLE_ENV, "true")
    state.select_tools(("stale_tool",))

    runtime.start_run_state("code-puppy")
    assert state.selected_tools() == ()

    state.select_tools(("android_browser_open_url",))
    runtime.end_run_state("code-puppy")

    assert state.selected_tools() == ()
