"""Register DroidPuppy's primary-agent tool curation policy."""

from __future__ import annotations

from code_puppy.callbacks import register_callback

from .tooling import filter_agent_tools

register_callback("filter_agent_tools", filter_agent_tools)
