#!/usr/bin/env python3
"""Safely remove explicitly approved Puppy-created ephemeral artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ALLOWED_CLASSES = {"ephemeral-derivative", "temporary-transport"}
DEFAULT_ROOTS = (Path.home() / "tmp", Path.home() / ".code_puppy" / "tool_output_spill")


class Refusal(ValueError):
    """Raised when a cleanup request violates retention policy."""


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _git_root(path: Path) -> Path | None:
    probe = subprocess.run(
        ["git", "-C", str(path.parent), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if probe.returncode != 0:
        return None
    return Path(probe.stdout.strip()).resolve()


def _is_git_tracked(path: Path) -> bool:
    root = _git_root(path)
    if root is None or not _inside(path, root):
        return False
    relative = path.relative_to(root)
    probe = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--error-unmatch", "--", str(relative)],
        capture_output=True,
        check=False,
    )
    return probe.returncode == 0


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate(entry: dict[str, Any], roots: tuple[Path, ...]) -> Path:
    raw_path = entry.get("path")
    if not isinstance(raw_path, str) or not raw_path.startswith("/"):
        raise Refusal("path must be an absolute string")
    if entry.get("owner") != "puppy-created":
        raise Refusal("owner must be puppy-created")
    if entry.get("class") not in ALLOWED_CLASSES:
        raise Refusal("artifact class is not ephemeral")
    if entry.get("cleanup_approved") is not True:
        raise Refusal("cleanup_approved must be true")
    if not str(entry.get("reason") or "").strip():
        raise Refusal("cleanup reason is required")

    lexical = Path(raw_path).expanduser()
    if lexical.is_symlink():
        raise Refusal("symlinks are never cleanup targets")
    path = lexical.resolve(strict=True)
    if not any(_inside(path, root) for root in roots):
        raise Refusal("path is outside approved roots")
    if not path.is_file():
        raise Refusal("target must be a regular file")
    if _is_git_tracked(path):
        raise Refusal("Git-tracked files are never ephemeral cleanup targets")
    return path


def load_manifest(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("version") != 1:
        raise Refusal("manifest version must be 1")
    artifacts = data.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise Refusal("manifest must contain at least one artifact")
    if not all(isinstance(item, dict) for item in artifacts):
        raise Refusal("every artifact must be an object")
    return artifacts


def cleanup(
    entries: list[dict[str, Any]],
    roots: tuple[Path, ...],
    *,
    apply: bool,
) -> list[dict[str, Any]]:
    validated = [(entry, validate(entry, roots)) for entry in entries]
    now = datetime.now(UTC).isoformat()
    receipts = []
    for entry, path in validated:
        receipt = {
            "path": str(path),
            "class": entry["class"],
            "reason": entry["reason"],
            "bytes": path.stat().st_size,
            "sha256": _sha256(path),
            "checked_at": now,
            "result": "would_delete",
        }
        if apply:
            path.unlink()
            receipt["result"] = "deleted"
        receipts.append(receipt)
    return receipts


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument(
        "--allowed-root",
        action="append",
        default=[],
        type=Path,
        help="additional cleanup root; may be repeated",
    )
    parser.add_argument("--apply", action="store_true", help="perform deletion")
    parser.add_argument("--receipt", type=Path, help="required with --apply")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.apply and args.receipt is None:
        raise SystemExit("--receipt is required with --apply")
    roots = tuple(
        root.expanduser().resolve() for root in (*DEFAULT_ROOTS, *args.allowed_root)
    )
    try:
        entries = load_manifest(args.manifest)
        receipts = cleanup(entries, roots, apply=args.apply)
    except (OSError, json.JSONDecodeError, Refusal) as exc:
        raise SystemExit(f"refused: {exc}") from exc

    payload = {"version": 1, "apply": args.apply, "receipts": receipts}
    rendered = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if args.receipt:
        args.receipt.parent.mkdir(parents=True, exist_ok=True)
        args.receipt.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
