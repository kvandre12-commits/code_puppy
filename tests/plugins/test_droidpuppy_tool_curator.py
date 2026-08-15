from __future__ import annotations

from code_puppy.plugins.droidpuppy_tool_curator.tooling import (
    filter_agent_tools,
    resolve_toolset,
)


def test_curated_toolset_limits_only_primary_droidpuppy_tools() -> None:
    tools = [
        "read_file",
        "android_open",
        "android_eyes_worker_run_once",
        "droidpuppy_doctor",
        "droidpuppy_world_replay",
    ]

    assert filter_agent_tools("code-puppy", tools, toolset="curated") == [
        "read_file",
        "android_open",
        "droidpuppy_doctor",
    ]


def test_full_toolset_and_non_primary_agents_keep_all_tools() -> None:
    tools = ["android_open", "android_eyes_inbox_scan", "droidpuppy_world_replay"]

    assert filter_agent_tools("code-puppy", tools, toolset="full") == tools
    assert filter_agent_tools("specialist", tools, toolset="minimal") == tools


def test_toolset_aliases_and_unknown_values_are_deterministic() -> None:
    assert resolve_toolset("all") == "full"
    assert resolve_toolset("lean") == "minimal"
    assert resolve_toolset("something-unrecognized") == "curated"
