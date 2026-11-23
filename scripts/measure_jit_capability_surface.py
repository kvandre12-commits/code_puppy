#!/usr/bin/env python3
"""Measure model-boundary tool schemas before, during, and after JIT binding."""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import io
import json
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

FULL_TOOLSET_ENV = "CODE_PUPPY_DROIDPUPPY_TOOLSET"
RUNTIME_PROFILE_ENV = "CODE_PUPPY_RUNTIME_PROFILE"


def canonical_tool_payload(function_tools: list[Any]) -> bytes:
    """Serialize the exact model-boundary ToolDefinition records canonically."""
    records = sorted(
        (dataclasses.asdict(tool) for tool in function_tools),
        key=lambda record: record["name"],
    )
    return json.dumps(
        records,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def tokenizer_count(payload: bytes) -> tuple[int | None, str | None]:
    """Count canonical payload tokens with an installed tokenizer, if present."""
    try:
        import tiktoken
    except ImportError:
        return None, None
    encoding = tiktoken.get_encoding("o200k_base")
    return len(encoding.encode(payload.decode("utf-8"))), "tiktoken:o200k_base"


def measure_tools(label: str, function_tools: list[Any]) -> dict[str, Any]:
    payload = canonical_tool_payload(function_tools)
    tokens, tokenizer = tokenizer_count(payload)
    names = [tool.name for tool in function_tools]
    droid_names = [
        name
        for name in names
        if name.startswith(("android_", "droidpuppy_", "discover_android_"))
    ]
    return {
        "label": label,
        "tool_count": len(names),
        "droid_tool_count": len(droid_names),
        "canonical_schema_bytes": len(payload),
        "canonical_schema_sha256": hashlib.sha256(payload).hexdigest(),
        "canonical_schema_tokens": tokens,
        "tokenizer": tokenizer,
        "tool_names": names,
        "droid_tool_names": droid_names,
    }


def _capture_surface(
    label: str,
    *,
    jit_enabled: bool,
    capability_id: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    from pydantic_ai import Agent
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    from code_puppy.plugins.android_capability_discovery import runtime, state
    from code_puppy.tools import register_tools_for_agent

    if jit_enabled:
        os.environ[runtime.ENABLE_ENV] = "1"
    else:
        os.environ.pop(runtime.ENABLE_ENV, None)

    captured: list[Any] = []

    def capture_model(_messages: list[Any], info: Any) -> ModelResponse:
        captured.extend(info.function_tools)
        return ModelResponse(parts=[TextPart("captured")])

    pydantic_agent = Agent(FunctionModel(capture_model))
    register_tools_for_agent(pydantic_agent, [], agent_name="code-puppy")
    resolution = None
    if jit_enabled:
        runtime.attach_dynamic_toolset(
            type("HostAgent", (), {"name": "code-puppy"})(), pydantic_agent
        )
        state.begin_run()
        if capability_id is None:
            state.release_tools()
        else:
            resolution = runtime.discover(capability_id)
    pydantic_agent.run_sync("capture the model-boundary tool surface")
    return measure_tools(label, captured), resolution


def _delta(full: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "tool_count_change": state["tool_count"] - full["tool_count"],
        "canonical_schema_bytes_change": (
            state["canonical_schema_bytes"] - full["canonical_schema_bytes"]
        ),
    }
    full_tokens = full.get("canonical_schema_tokens")
    state_tokens = state.get("canonical_schema_tokens")
    result["canonical_schema_tokens_change"] = (
        state_tokens - full_tokens
        if isinstance(full_tokens, int) and isinstance(state_tokens, int)
        else None
    )
    return result


def benchmark() -> dict[str, Any]:
    """Run the offline model-boundary benchmark and return its receipt."""
    os.environ[RUNTIME_PROFILE_ENV] = "full"
    os.environ[FULL_TOOLSET_ENV] = "full"
    os.environ["XDG_CONFIG_HOME"] = str(REPO_ROOT / ".benchmark-empty-config")

    # Several legacy display plugins write terminal palette sequences at import
    # time. Keep the machine receipt clean while still loading the real catalog.
    import_log = io.StringIO()
    with redirect_stdout(import_log), redirect_stderr(import_log):
        from code_puppy import plugins
        from code_puppy.plugins import _load_builtin_plugins

        loaded_builtin = _load_builtin_plugins(Path(plugins.__file__).parent)

    full, _ = _capture_surface("full-ambient", jit_enabled=False)
    permanent, _ = _capture_surface("jit-permanent", jit_enabled=True)
    resolved, resolution = _capture_surface(
        "jit-resolved-open-url",
        jit_enabled=True,
        capability_id="android.browser.open_url",
    )
    released, _ = _capture_surface("jit-released", jit_enabled=True)
    states = [full, permanent, resolved, released]

    return {
        "schema_version": 1,
        "benchmark": "jit-capability-model-boundary",
        "generated_at": datetime.now(UTC).isoformat(),
        "source_commit": "5a8d24be",
        "claims": {
            "uses_network": False,
            "contacts_provider": False,
            "mutates_live_runtime": False,
            "measures_model_boundary_tool_definitions": True,
            "token_count_is_provider_billing": False,
        },
        "method": {
            "runtime_profile": "full",
            "ambient_droidpuppy_toolset": "full",
            "config": "isolated empty XDG_CONFIG_HOME",
            "plugin_tiers": "repository built-ins only",
            "tokenizer": states[0]["tokenizer"],
            "token_basis": "canonical JSON serialization of model-boundary ToolDefinition records",
        },
        "loaded_builtin_plugin_count": len(loaded_builtin),
        "states": states,
        "deltas_from_full": {
            state["label"]: _delta(full, state) for state in states[1:]
        },
        "live_resolution": resolution,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    receipt = benchmark()
    rendered = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
