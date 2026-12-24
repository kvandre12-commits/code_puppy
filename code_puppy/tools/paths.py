"""Native-vs-virtual path boundary: one normalization point for tool paths.

Two path universes meet at the file-tool interface and must never be confused:

* **Native paths** -- real paths on this machine (``os.path`` semantics:
  ``/data/...`` on Android/Linux, ``C:\\Users\\...`` on Windows). Relative
  native paths resolve against the process cwd (or the embedder's
  working-directory override).
* **Virtual paths** -- paths inside an installed
  :class:`~code_puppy.tools.io_backends.FileSystemBackend` (an editor host's
  unsaved buffers, a sandbox, a remote store). The backend contract requires
  absolute, already-normalized paths; the flavor is declared by the backend
  via an optional ``path_flavor`` attribute (``"posix"`` / ``"windows"``),
  defaulting to ``"posix"``.

:func:`resolve_tool_path` is the interface boundary. Callers hand it whatever
the model/user supplied (relative or absolute, native or virtual separators);
it absolutizes against the right base, in the right flavor, *before* the path
crosses into ``fs_access`` / the backend. The backend's own validation is
deliberately **not** weakened: a relative path reaching a backend is still a
contract violation -- it just can no longer happen, because normalization
happens here, at the boundary, instead of relying on every call site to
remember ``os.path.abspath`` (which resolves against the wrong cwd and with
the wrong flavor when a backend/session override is active).

Flavor helpers (:func:`normalize_posix_path`, :func:`normalize_windows_path`)
use :mod:`posixpath` / :mod:`ntpath` directly so Windows and virtual-POSIX
behavior is testable on any host OS (Linux CI, Android/Termux, Windows).
"""

from __future__ import annotations

import contextvars
import os
from typing import Optional

# ---------------------------------------------------------------------------
# Active working directory (async-safe base for relative path resolution)
# ---------------------------------------------------------------------------
# Default base is os.getcwd(); embedders (ACP editor sessions carry their own
# cwd) can override WITHOUT os.chdir (which would corrupt SDK I/O and
# concurrent sessions). A ContextVar isolates per task and propagates to
# to_thread workers, so a relative tool path in any session resolves against
# that session's directory even when the process cwd is somewhere else.
_WORKING_DIR: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "code_puppy_working_dir", default=None
)


def set_working_directory(path: Optional[str]) -> contextvars.Token:
    """Override the base dir for relative path resolution in this context.

    Returns a token; pass it to :func:`reset_working_directory` to restore.
    """
    return _WORKING_DIR.set(path)


def reset_working_directory(token: contextvars.Token) -> None:
    """Restore the working directory to its value before ``set``."""
    _WORKING_DIR.reset(token)


def get_working_directory() -> str:
    """The active base dir for relative paths (override, else process CWD)."""
    return _WORKING_DIR.get() or os.getcwd()


# ---------------------------------------------------------------------------
# Flavor-specific normalization (pure functions; testable on any host)
# ---------------------------------------------------------------------------
def normalize_posix_path(path: str, *, base: Optional[str] = None) -> str:
    """Absolutize ``path`` with POSIX semantics (virtual FS / Linux / Android).

    Relative paths join onto ``base`` (or the active working directory).
    ``.``/``..`` segments are collapsed lexically -- virtual filesystems have
    no symlinks to chase, and lexical collapse is what a POSIX backend's
    string-keyed store expects. A leading ``~`` is *not* expanded: ``~`` is a
    native-home concept, meaningless inside a virtual filesystem.
    """
    if path.startswith("/"):
        return _norm_posix(path)
    root = base if base is not None else get_working_directory()
    return _norm_posix(root.rstrip("/") + "/" + path) if path else _norm_posix(root)


def _norm_posix(path: str) -> str:
    parts: list[str] = []
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
            continue
        parts.append(part)
    return "/" + "/".join(parts)


def normalize_windows_path(path: str, *, base: Optional[str] = None) -> str:
    """Absolutize ``path`` with Windows semantics via :mod:`ntpath`.

    Handles drive-relative (``C:foo`` -> ``<base-drive>:\\foo`` semantics of
    ``ntpath.join``), rooted (``\\foo``), UNC (``\\\\srv\\share\\foo``), and
    ``/`` separators. Usable on any host OS.
    """
    import ntpath

    if not path:
        root = base if base is not None else get_working_directory()
        return ntpath.normpath(root)
    if ntpath.isabs(path):
        return ntpath.normpath(path)
    root = base if base is not None else get_working_directory()
    return ntpath.normpath(ntpath.join(root, path))


def _backend_path_flavor() -> Optional[str]:
    """Return the installed backend's declared path flavor, or None (native)."""
    from code_puppy.tools.io_backends import get_filesystem_backend

    backend = get_filesystem_backend()
    if backend is None:
        return None
    flavor = getattr(backend, "path_flavor", "posix")
    return flavor if isinstance(flavor, str) and flavor else "posix"


# ---------------------------------------------------------------------------
# The boundary
# ---------------------------------------------------------------------------
def resolve_tool_path(file_path: str) -> str:
    """Normalize a tool-supplied path into the absolute form its FS expects.

    * **Backend installed (virtual FS):** the path is virtual. A relative
      path joins onto the active working directory (the ACP session cwd, else
      the process cwd) and is normalized in the *backend's* flavor --
      ``posixpath`` by default, ``ntpath`` if the backend declares
      ``path_flavor = "windows"``. Backslash separators in a relative virtual
      path are converted to ``/`` for POSIX backends (models on Windows emit
      ``pkg\\mod.py``; a POSIX-keyed store would otherwise miss). Native
      ``~`` is not expanded (meaningless in a virtual FS).
    * **No backend (native FS):** classic native semantics -- expand ``~``,
      then absolutize against the active working directory using the host
      OS rules (``C:\\...`` on Windows, ``/data/...`` on Linux/Android).

    This is the *only* place tool paths are absolutized. ``fs_access`` and
    ``FileSystemBackend`` implementations keep their strict absolute-path
    contract untouched.
    """
    flavor = _backend_path_flavor()
    if flavor == "windows":
        return normalize_windows_path(file_path)
    if flavor is not None:  # virtual POSIX backend
        cleaned = file_path.replace("\\", "/")
        return normalize_posix_path(cleaned)
    expanded = os.path.expanduser(file_path)
    if os.path.isabs(expanded):
        return os.path.abspath(expanded)
    return os.path.abspath(os.path.join(get_working_directory(), expanded))


# Backwards-compatible name: ``common.resolve_path`` re-exports this, and
# ``fs_access`` / ``io_backends`` docs reference it as the boundary function.
resolve_path = resolve_tool_path


def join_tool_path(directory: str, name: str) -> str:
    """Join ``name`` onto an already-resolved ``directory`` in the right flavor.

    Used by traversal (``fs_access.walk``) so a virtual POSIX backend never
    sees a native ``os.path.join`` result (which on Windows would inject
    backslashes, and on POSIX would be fine only by accident).
    """
    flavor = _backend_path_flavor()
    if flavor == "windows":
        import ntpath

        return ntpath.join(directory, name)
    if flavor is not None:
        return directory.rstrip("/") + "/" + name if directory != "/" else "/" + name
    return os.path.join(directory, name)


def tool_basename(path: str) -> str:
    """Basename in the active FS flavor (for diff headers etc.)."""
    flavor = _backend_path_flavor()
    if flavor == "windows":
        import ntpath

        return ntpath.basename(path)
    if flavor is not None:
        return path.rstrip("/").rsplit("/", 1)[-1]
    return os.path.basename(path)


def tool_dirname(path: str) -> str:
    """Dirname in the active FS flavor."""
    flavor = _backend_path_flavor()
    if flavor == "windows":
        import ntpath

        return ntpath.dirname(path)
    if flavor is not None:
        head = path.rstrip("/").rsplit("/", 1)[0]
        return head if head else "/"
    return os.path.dirname(path)


__all__ = [
    "get_working_directory",
    "reset_working_directory",
    "resolve_path",
    "resolve_tool_path",
    "set_working_directory",
    "normalize_posix_path",
    "normalize_windows_path",
    "join_tool_path",
    "tool_basename",
    "tool_dirname",
]
