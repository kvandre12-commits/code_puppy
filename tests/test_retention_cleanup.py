from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.retention_cleanup import Refusal, cleanup, load_manifest, validate


def entry(path: Path, **overrides):
    value = {
        "path": str(path),
        "owner": "puppy-created",
        "class": "ephemeral-derivative",
        "cleanup_approved": True,
        "reason": "test complete",
    }
    value.update(overrides)
    return value


def test_dry_run_preserves_file(tmp_path: Path):
    artifact = tmp_path / "contact-sheet.jpg"
    artifact.write_bytes(b"temporary")

    receipts = cleanup([entry(artifact)], (tmp_path,), apply=False)

    assert artifact.exists()
    assert receipts[0]["result"] == "would_delete"
    assert receipts[0]["bytes"] == 9
    assert len(receipts[0]["sha256"]) == 64


def test_apply_deletes_only_validated_file(tmp_path: Path):
    artifact = tmp_path / "transport.apk"
    artifact.write_bytes(b"staged")

    receipts = cleanup(
        [entry(artifact, **{"class": "temporary-transport"})],
        (tmp_path,),
        apply=True,
    )

    assert not artifact.exists()
    assert receipts[0]["result"] == "deleted"


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"owner": "user-owned"}, "owner"),
        ({"class": "project-evidence"}, "class"),
        ({"cleanup_approved": False}, "cleanup_approved"),
        ({"reason": ""}, "reason"),
    ],
)
def test_refuses_unapproved_ownership_or_class(tmp_path: Path, overrides, message):
    artifact = tmp_path / "artifact.bin"
    artifact.write_bytes(b"data")

    with pytest.raises(Refusal, match=message):
        validate(entry(artifact, **overrides), (tmp_path,))


def test_refuses_file_outside_approved_roots(tmp_path: Path):
    approved = tmp_path / "approved"
    approved.mkdir()
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"data")

    with pytest.raises(Refusal, match="outside approved roots"):
        validate(entry(outside), (approved,))


def test_refuses_symlink(tmp_path: Path):
    target = tmp_path / "target.bin"
    target.write_bytes(b"data")
    link = tmp_path / "link.bin"
    link.symlink_to(target)

    with pytest.raises(Refusal, match="symlinks"):
        validate(entry(link), (tmp_path,))


def test_manifest_requires_version_and_artifacts(tmp_path: Path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"version": 1, "artifacts": []}))

    with pytest.raises(Refusal, match="at least one"):
        load_manifest(manifest)
