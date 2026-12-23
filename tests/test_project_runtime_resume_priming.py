"""Tests for Project OS resume priming (read-only agent re-priming)."""

from __future__ import annotations

import json

from code_puppy.plugins.project_runtime import (
    commands,
    register_callbacks,
    resume_priming,
    store,
)


def _use_tmp_state(tmp_path, monkeypatch):
    state_file = tmp_path / "project_runs.json"
    monkeypatch.setattr(store, "STATE_FILE", str(state_file))
    return state_file


def _patch_run(state_file, run_id: str, **updates: str) -> None:
    state = json.loads(state_file.read_text(encoding="utf-8"))
    state["runs"][run_id].update(updates)
    state_file.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def test_no_runs_returns_none_for_hook_and_message_for_command(tmp_path, monkeypatch):
    _use_tmp_state(tmp_path, monkeypatch)

    # load_prompt hook stays silent on an empty kennel ("skip me").
    assert resume_priming.build_resume_brief() is None
    # The explicit command, by contrast, gives the operator a friendly note.
    assert resume_priming.format_resume_command() == "No active Project Run to resume."


def test_selects_most_recent_active_run_and_skips_terminal(tmp_path, monkeypatch):
    state_file = _use_tmp_state(tmp_path, monkeypatch)
    store.create_run(
        project="Code Puppy",
        objective="Old finished work",
        run_id="run-done",
        status="ready",
        next_action="should be ignored",
    )
    store.complete_run("run-done", detail="wrapped up")
    _patch_run(state_file, "run-done", updated_at="2026-01-09T00:00:00+00:00")

    store.create_run(
        project="SharpEdge",
        objective="Build resume priming",
        run_id="run-active",
        status="sleeping",
        checkpoint="observer seam identified",
        next_action="wire load_prompt hook",
    )
    _patch_run(state_file, "run-active", updated_at="2026-01-08T00:00:00+00:00")

    run = resume_priming.select_resume_run()
    assert run is not None
    # run-done is newer but terminal -> skipped in favour of the active run.
    assert run.run_id == "run-active"

    brief = resume_priming.build_resume_brief()
    assert brief is not None
    assert "## Project OS - Resume Brief" in brief
    assert "`run-active`" in brief
    assert "Build resume priming" in brief
    assert "observer seam identified" in brief
    assert "wire load_prompt hook" in brief
    assert "run-done" not in brief


def test_brief_surfaces_only_recent_events_in_order(tmp_path, monkeypatch):
    _use_tmp_state(tmp_path, monkeypatch)
    store.create_run(
        project="Code Puppy",
        objective="Event tail test",
        run_id="run-events",
        status="running",
        next_action="keep going",
    )
    for idx in range(8):
        store.record_event(
            "run-events",
            "artifact_created",
            payload_summary=f"artifact-{idx}",
        )

    brief = resume_priming.build_resume_brief(max_events=3)
    assert brief is not None
    # Only the last 3 artifacts should appear, oldest-of-the-tail first.
    assert "artifact-5" in brief
    assert "artifact-6" in brief
    assert "artifact-7" in brief
    assert "artifact-4" not in brief
    assert brief.index("artifact-5") < brief.index("artifact-7")


def test_missing_next_action_renders_placeholder(tmp_path, monkeypatch):
    _use_tmp_state(tmp_path, monkeypatch)
    store.create_run(
        project="Code Puppy",
        objective="No next action",
        run_id="run-bare",
        status="ready",
    )

    brief = resume_priming.build_resume_brief()
    assert brief is not None
    assert "_(no stored next_action)_" in brief


def test_load_prompt_hook_is_fail_soft(monkeypatch):
    def _boom():
        raise RuntimeError("durable state on fire")

    monkeypatch.setattr(resume_priming, "build_resume_brief", _boom)
    # The hook must swallow errors and return None rather than crash boot.
    assert register_callbacks._on_load_prompt() is None


def test_resume_brief_command_is_read_only(tmp_path, monkeypatch):
    state_file = _use_tmp_state(tmp_path, monkeypatch)
    store.create_run(
        project="Code Puppy",
        objective="Read only check",
        run_id="run-ro",
        status="ready",
        next_action="do the thing",
    )
    before = state_file.read_text(encoding="utf-8")

    output = commands.dispatch(["resume-brief"])

    assert "## Project OS - Resume Brief" in output
    assert "do the thing" in output
    assert state_file.read_text(encoding="utf-8") == before


def test_resume_brief_command_rejects_arguments(tmp_path, monkeypatch):
    _use_tmp_state(tmp_path, monkeypatch)

    try:
        commands.dispatch(["resume-brief", "--now"])
    except ValueError as exc:
        assert "resume-brief does not accept arguments" in str(exc)
    else:  # pragma: no cover - defensive
        raise AssertionError("expected resume-brief to reject arguments")
