"""Regression tests for structured shell-execution failures."""

import asyncio

from code_puppy.tools import command_runner


def test_executor_exception_returns_valid_shell_output(monkeypatch):
    """The exception path must satisfy every required Pydantic field."""

    def explode(*_args, **_kwargs):
        raise RuntimeError("executor exploded")

    monkeypatch.setattr(command_runner, "_run_command_sync", explode)

    result = asyncio.run(
        command_runner._run_command_inner(
            "echo never-runs",
            cwd=None,
            timeout=1,
            group_id="regression-test",
            silent=True,
        )
    )

    assert result.success is False
    assert result.exit_code == -1
    assert result.execution_time is None
    assert result.timeout is False
    assert "executor exploded" in result.error
