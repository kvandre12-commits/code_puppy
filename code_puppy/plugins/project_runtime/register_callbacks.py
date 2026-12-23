"""Register Project OS runtime commands and resume priming.

Hooks wired:
* ``custom_command``      -> handles ``/project`` and subcommands
* ``custom_command_help`` -> advertises ``/project`` in the /help menu
* ``load_prompt``         -> re-primes the agent with its last active run
"""

from __future__ import annotations

from code_puppy.callbacks import register_callback

from . import commands, resume_priming


def _on_load_prompt() -> str | None:
    """Sync ``load_prompt`` hook — returns the resume brief or ``None``.

    Fail-soft: durable state not being ready must never break boot, so any
    hiccup drops us to ``None`` (the "skip me" signal) rather than raising.
    """
    try:
        return resume_priming.build_resume_brief()
    except Exception:  # noqa: BLE001 — a priming miss must never crash the agent.
        return None


register_callback("custom_command", commands.handle)
register_callback("custom_command_help", commands.help_entries)
register_callback("load_prompt", _on_load_prompt)
