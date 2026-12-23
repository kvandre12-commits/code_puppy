"""Resume priming — hand a returning agent its own last train of thought.

This is the *observer-friendly* half of Project OS: instead of gating the
agent behind leases and grants, we simply reload the most recent **active**
Project Run and re-prime the agent's context with its checkpoint, its stored
``next_action``, and the tail of its causal event history.

Everything here is **read-only**. It never creates, mutates, schedules, or
executes anything — it reads durable state and formats a briefing. That makes
it safe to fire automatically on every ``load_prompt`` without touching the
governance machinery.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from . import store

# Statuses that mean "this run is finished" — never worth resuming.
TERMINAL_STATUSES = frozenset({"completed", "failed", "archived"})

# How many of the most recent events to surface in the brief. Enough to
# reconstruct the recent causal story without drowning the system prompt.
DEFAULT_MAX_EVENTS = 5

_BRIEF_HEADER = "## Project OS - Resume Brief"
_NO_RUN_MESSAGE = "No active Project Run to resume."


def select_resume_run(
    state: Mapping[str, Any] | None = None,
) -> store.ProjectRun | None:
    """Return the most-recently-updated non-terminal run, or ``None``.

    ``store.list_runs`` already returns runs sorted by ``updated_at`` (then
    ``run_id``) descending, so the first active run we encounter is the one
    the operator most plausibly walked away from.
    """
    runs = _runs_from(state)
    for run in runs:
        if run.status not in TERMINAL_STATUSES:
            return run
    return None


def _runs_from(state: Mapping[str, Any] | None) -> list[store.ProjectRun]:
    """Load runs either from a caller-supplied state map or the durable store."""
    if state is None:
        return store.list_runs()
    raw_runs = state.get("runs", {})
    if not isinstance(raw_runs, dict):
        return []
    runs = [
        store.run_from_dict(raw) for raw in raw_runs.values() if isinstance(raw, dict)
    ]
    return sorted(
        runs,
        key=lambda run: (run.updated_at, run.run_id),
        reverse=True,
    )


def _recent_events(
    run_id: str,
    *,
    max_events: int,
    state: Mapping[str, Any] | None,
) -> list[store.EventRecord]:
    """Return up to ``max_events`` most-recent events for ``run_id``."""
    if max_events <= 0:
        return []
    events = _events_for_run(run_id, state)
    # ``list_events``/our local sort both yield ascending by timestamp; the
    # tail is therefore the most recent slice.
    return events[-max_events:]


def _events_for_run(
    run_id: str,
    state: Mapping[str, Any] | None,
) -> list[store.EventRecord]:
    if state is None:
        return store.list_events(run_id)
    raw_events = state.get("events", {})
    if not isinstance(raw_events, dict):
        return []
    events = [
        store.event_from_dict(raw)
        for raw in raw_events.values()
        if isinstance(raw, dict) and raw.get("run_id") == run_id
    ]
    return sorted(events, key=lambda event: (event.timestamp, event.event_id))


def build_resume_brief(
    *,
    max_events: int = DEFAULT_MAX_EVENTS,
    state: Mapping[str, Any] | None = None,
) -> str | None:
    """Build the resume brief for the agent, or ``None`` when nothing is active.

    Returning ``None`` is the ``load_prompt`` contract for "skip me" — on a
    fresh kennel with no runs, we stay silent rather than inject noise.
    """
    run = select_resume_run(state)
    if run is None:
        return None
    events = _recent_events(run.run_id, max_events=max_events, state=state)
    return format_resume_brief(run, events)


def format_resume_brief(
    run: store.ProjectRun,
    events: list[store.EventRecord],
) -> str:
    """Render a run + its recent events as a system-prompt fragment."""
    lines = [
        _BRIEF_HEADER,
        "",
        (
            "_Picking up where the last session left off. This is a read-only "
            "briefing from durable Project OS state._"
        ),
        "",
        f"- run       : `{run.run_id}`",
        f"- project   : {run.project}",
        f"- objective : {run.objective}",
        f"- status    : {run.status}",
    ]
    if run.updated_at:
        lines.append(f"- updated   : {run.updated_at}")
    if run.checkpoint:
        lines.append(f"- checkpoint: {run.checkpoint}")

    lines.extend(["", "### Next action"])
    lines.append(run.next_action.strip() or "_(no stored next_action)_")

    lines.extend(["", "### Recent events"])
    if not events:
        lines.append("_(no events recorded yet)_")
    else:
        for event in events:
            summary = event.payload_summary or event.event_type
            lines.append(f"- [{event.timestamp}] {event.event_type}: {summary}")

    return "\n".join(lines)


def format_resume_command(
    *,
    max_events: int = DEFAULT_MAX_EVENTS,
    state: Mapping[str, Any] | None = None,
) -> str:
    """Brief for the ``/project resume-brief`` command.

    Unlike the ``load_prompt`` hook, the operator asked for this explicitly,
    so an empty result returns a friendly message instead of silence.
    """
    brief = build_resume_brief(max_events=max_events, state=state)
    return brief if brief is not None else _NO_RUN_MESSAGE
