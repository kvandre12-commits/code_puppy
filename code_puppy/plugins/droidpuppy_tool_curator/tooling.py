"""Policy for keeping DroidPuppy's primary-agent tool surface understandable."""

from __future__ import annotations

import os

TOOLSET_ENV = "CODE_PUPPY_DROIDPUPPY_TOOLSET"
_MAIN_AGENTS = {None, "code-puppy"}
_DROID_PREFIXES = ("android_", "droidpuppy_")

_MINIMAL_TOOLS = frozenset(
    {
        "android_capability_graph",
        "android_notification_send",
        "android_open",
        "android_setup_doctor",
        "android_setup_next_steps",
        "android_workflow_history",
        "android_workflow_plan",
        "android_workflow_record_outcome",
        "droidpuppy_context_packet",
        "droidpuppy_context_record",
        "droidpuppy_doctor",
    }
)

# A practical knife roll: discovery/planning plus one direct route for each
# major Android surface. Specialist/report/example tools remain registered and
# are available with CODE_PUPPY_DROIDPUPPY_TOOLSET=full.
_CURATED_TOOLS = _MINIMAL_TOOLS | frozenset(
    {
        "android_browser_click_selector",
        "android_browser_fill_input",
        "android_browser_open_url",
        "android_browser_read_page",
        "android_capture_screenshot",
        "android_cdp_doctor",
        "android_cdp_list_targets",
        "android_dumpsys_snapshot",
        "android_find_apps",
        "android_handoff_file",
        "android_handoff_text",
        "android_handoff_url",
        "android_input_keyevent",
        "android_input_swipe",
        "android_input_tap",
        "android_input_text",
        "android_intent_send",
        "android_launch_app",
        "android_logcat_recent",
        "android_open_settings",
        "android_reconnect_doctor",
        "android_reconnect_quick",
        "android_share_text",
        "android_support_bundle_collect",
        "android_support_bundle_summarize",
        "android_ui_dump_find",
        "android_ui_dump_hierarchy",
        "android_ui_tap_match",
        "android_ui_text_into_match",
        "droidpuppy_context_append_journal",
        "droidpuppy_world_doctor",
        "droidpuppy_world_perceive",
        "droidpuppy_world_submit_action",
        "droidpuppy_world_tick",
    }
)


def resolve_toolset(raw: str | None = None) -> str:
    """Normalize the configured toolset, safely defaulting to curated."""
    value = raw if raw is not None else os.environ.get(TOOLSET_ENV, "")
    normalized = value.strip().lower().replace("_", "-")
    if normalized in {"full", "all", "debug"}:
        return "full"
    if normalized in {"minimal", "min", "lean"}:
        return "minimal"
    return "curated"


def filter_agent_tools(
    agent_name: str | None,
    tool_names: list[str],
    *,
    toolset: str | None = None,
) -> list[str]:
    """Curate DroidPuppy tools for the primary agent without unregistering them."""
    if agent_name not in _MAIN_AGENTS:
        return list(tool_names)

    resolved = resolve_toolset(toolset)
    if resolved == "full":
        return list(tool_names)

    allowed = _MINIMAL_TOOLS if resolved == "minimal" else _CURATED_TOOLS
    return [
        name
        for name in tool_names
        if not name.startswith(_DROID_PREFIXES) or name in allowed
    ]


def curated_tool_names() -> list[str]:
    """Return the stable curated DroidPuppy surface for docs and tests."""
    return sorted(_CURATED_TOOLS)
