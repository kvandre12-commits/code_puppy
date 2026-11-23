from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "measure_jit_capability_surface.py"
RECEIPT = (
    REPO_ROOT
    / "evidence"
    / "benchmarks"
    / "jit-capability-model-boundary-20261123.json"
)

SPEC = importlib.util.spec_from_file_location("measure_jit_capability_surface", SCRIPT)
measure = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(measure)


def load_receipt(path: pathlib.Path = RECEIPT) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def states_by_label(receipt: dict[str, object]) -> dict[str, dict[str, object]]:
    states = receipt["states"]
    assert isinstance(states, list)
    return {state["label"]: state for state in states}


def test_published_receipt_proves_surface_contraction_and_release():
    receipt = load_receipt()
    states = states_by_label(receipt)
    full = states["full-ambient"]
    permanent = states["jit-permanent"]
    resolved = states["jit-resolved-open-url"]
    released = states["jit-released"]

    assert full["tool_count"] == 223
    assert full["droid_tool_count"] == 146
    assert permanent["tool_count"] == 78
    assert permanent["droid_tool_names"] == ["discover_android_capability"]
    assert set(resolved["droid_tool_names"]) == {
        "android_browser_open_url",
        "android_open",
        "discover_android_capability",
    }
    assert released["canonical_schema_sha256"] == permanent["canonical_schema_sha256"]
    assert released["canonical_schema_tokens"] == permanent["canonical_schema_tokens"]
    assert (
        full["canonical_schema_tokens"] - permanent["canonical_schema_tokens"] == 13984
    )


def test_documented_receipt_hash_matches_published_bytes():
    digest = hashlib.sha256(RECEIPT.read_bytes()).hexdigest()
    docs = (REPO_ROOT / "docs" / "JIT_CAPABILITY_DISCOVERY.md").read_text(
        encoding="utf-8"
    )

    assert digest in docs


def test_receipt_refuses_provider_billing_claim():
    receipt = load_receipt()
    claims = receipt["claims"]
    assert claims == {
        "contacts_provider": False,
        "measures_model_boundary_tool_definitions": True,
        "mutates_live_runtime": False,
        "token_count_is_provider_billing": False,
        "uses_network": False,
    }
    assert receipt["method"]["tokenizer"] == "tiktoken:o200k_base"


def test_live_resolution_binds_only_native_url_handoff_tools():
    resolution = load_receipt()["live_resolution"]

    assert resolution["status"] == "RESOLVED"
    assert resolution["surface"] == "browser_launch"
    assert resolution["tools"] == ["android_browser_open_url", "android_open"]


def test_benchmark_reproduces_published_metrics(tmp_path):
    output = tmp_path / "receipt.json"
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--output", str(output)],
        capture_output=True,
        check=False,
        text=True,
        timeout=90,
    )

    assert completed.returncode == 0, completed.stderr
    reproduced = states_by_label(load_receipt(output))
    full = reproduced["full-ambient"]
    permanent = reproduced["jit-permanent"]
    resolved = reproduced["jit-resolved-open-url"]
    released = reproduced["jit-released"]

    assert [
        full["droid_tool_count"],
        permanent["droid_tool_count"],
        resolved["droid_tool_count"],
        released["droid_tool_count"],
    ] == [146, 1, 3, 1]
    assert full["tool_count"] - permanent["tool_count"] == 145
    assert full["canonical_schema_bytes"] - permanent["canonical_schema_bytes"] == 60238
    assert (
        full["canonical_schema_tokens"] - permanent["canonical_schema_tokens"] == 13984
    )
    assert released["canonical_schema_sha256"] == permanent["canonical_schema_sha256"]
