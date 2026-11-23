"""Resolve Android browser capability classes from the existing live graph."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

CAPABILITY_TOOLS: dict[str, tuple[str, ...]] = {
    "android.browser.open_url": (
        "android_browser_open_url",
        "android_open",
    ),
    "android.browser.dom.read": (
        "android_browser_read_page",
        "android_browser_get_html",
        "android_browser_list_links",
        "android_browser_get_text_by_selector",
    ),
    "android.browser.dom.act": (
        "android_browser_click_link_by_text",
        "android_browser_click_selector",
        "android_browser_fill_input",
        "android_browser_take_screenshot",
    ),
}

MANAGED_TOOLS = frozenset(
    tool_name
    for capability_tools in CAPABILITY_TOOLS.values()
    for tool_name in capability_tools
)


def _capability_records(graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
    records = graph.get("capabilities")
    if not isinstance(records, list):
        return {}
    return {
        str(record.get("capability_id")): record
        for record in records
        if isinstance(record, dict) and record.get("capability_id")
    }


def resolve_capability(
    capability_id: str,
    graph: dict[str, Any],
    available_tools: Collection[str],
) -> dict[str, Any]:
    """Resolve one known capability without manufacturing semantic aliases."""
    allowed = CAPABILITY_TOOLS.get(capability_id)
    if allowed is None:
        return {
            "status": "UNAVAILABLE",
            "capability_id": capability_id,
            "tools": [],
            "reason": "unknown_capability",
            "known_capabilities": sorted(CAPABILITY_TOOLS),
        }

    record = _capability_records(graph).get(capability_id)
    if record is None:
        return {
            "status": "UNAVAILABLE",
            "capability_id": capability_id,
            "tools": [],
            "reason": "capability_not_advertised",
            "blockers": [],
        }

    if record.get("availability") != "ready":
        return {
            "status": "UNAVAILABLE",
            "capability_id": capability_id,
            "tools": [],
            "reason": "provider_blocked",
            "blockers": list(record.get("blockers") or []),
            "surface": record.get("preferred_surface"),
        }

    routed = record.get("tools")
    routed_tools = set(routed) if isinstance(routed, list) else set()
    selected = tuple(
        tool_name
        for tool_name in allowed
        if tool_name in routed_tools and tool_name in available_tools
    )
    if not selected:
        return {
            "status": "UNAVAILABLE",
            "capability_id": capability_id,
            "tools": [],
            "reason": "no_executable_tools",
            "blockers": ["provider tools are not registered in this runtime"],
            "surface": record.get("preferred_surface"),
        }

    return {
        "status": "RESOLVED",
        "capability_id": capability_id,
        "tools": list(selected),
        "reason": "qualified_provider_available",
        "surface": record.get("preferred_surface"),
        "score": record.get("score"),
        "verification": record.get("verification"),
    }
