"""Regression tests: native-vs-virtual path boundary (``tools.paths``).

Bug report (screenshot): launching Puppy from another directory, typing a
plain prompt (``help``) fails with an absolute-path error, while ``/help``
works. Root cause: ``/help`` is handled inline by the slash-command handler
(no file I/O), but an ordinary prompt goes to the agent, whose file tools
must absolutize relative paths. The tool layer resolved against the
*process* cwd with native separators (``os.path.abspath``) and bypassed the
installed filesystem backend entirely -- so a session whose working
directory is virtual (ACP editor/sandbox) handed the backend a relative,
native-flavored path and the backend's absolute-path validation rejected it.

Fix: normalize at the interface boundary (``tools.paths.resolve_tool_path``)
-- native paths with native semantics, virtual paths in the backend's
flavor -- without weakening the backend contract (relative paths reaching a
backend directly still fail; only the boundary converts them).

These tests cover Linux/POSIX, Windows, and Android (Termux) shapes. The
virtual backend below is POSIX-keyed like a real editor host; a
``path_flavor = "windows"`` backend exercises the ntpath branch. Host-
independent flavor helpers are tested directly so they run on any OS.
"""

from __future__ import annotations

import ntpath
import os
import posixpath

import pytest

from code_puppy.tools import fs_access, io_backends, paths
from code_puppy.tools.io_backends import DirEntry


class StrictVirtualBackend:
    """POSIX-keyed virtual FS that *rejects* relative paths (the contract).

    Mirrors the reported failure: the backend demands absolute paths. If the
    boundary ever stops absolutizing, these tests fail loudly instead of
    silently reading the wrong (native) filesystem.
    """

    path_flavor = "posix"

    def __init__(self, files=None):
        self._files = dict(files or {})

    @staticmethod
    def _require_absolute(path):
        if not path.startswith("/"):
            raise ValueError(f"path must be absolute: {path!r}")

    def read_text_file(self, path, line=None, limit=None):
        self._require_absolute(path)
        if path not in self._files:
            raise FileNotFoundError(path)
        text = self._files[path]
        if line is None or limit is None:
            return text
        rows = text.splitlines(keepends=True)
        return "".join(rows[line - 1 : line - 1 + limit])

    def write_text_file(self, path, content):
        self._require_absolute(path)
        self._files[path] = content

    def exists(self, path):
        self._require_absolute(path)
        return self.is_file(path) or self.is_dir(path)

    def is_file(self, path):
        self._require_absolute(path)
        return path in self._files

    def is_dir(self, path):
        self._require_absolute(path)
        prefix = path.rstrip("/") + "/"
        return any(f.startswith(prefix) for f in self._files)

    def list_dir(self, path):
        self._require_absolute(path)
        if self.is_file(path):
            raise NotADirectoryError(path)
        if not self.is_dir(path):
            raise FileNotFoundError(path)
        prefix = path.rstrip("/") + "/"
        seen, entries = set(), []
        for f, content in self._files.items():
            if not f.startswith(prefix):
                continue
            head, sep, _ = f[len(prefix) :].partition("/")
            if head in seen:
                continue
            seen.add(head)
            entries.append(
                DirEntry(head, bool(sep), 0 if sep else len(content.encode()))
            )
        return entries

    def delete_file(self, path):
        self._require_absolute(path)
        if path not in self._files:
            raise FileNotFoundError(path)
        del self._files[path]

    def make_dirs(self, path):
        self._require_absolute(path)


@pytest.fixture
def virtual_backend():
    backend = StrictVirtualBackend(
        {
            "/work/proj/main.py": "print('hi')\n",
            "/work/proj/pkg/mod.py": "VALUE = 1\n",
        }
    )
    io_backends.set_filesystem_backend(backend)
    try:
        yield backend
    finally:
        io_backends.set_filesystem_backend(None)


@pytest.fixture
def session_cwd():
    token = paths.set_working_directory("/work/proj")
    try:
        yield token
    finally:
        paths.reset_working_directory(token)


# --- the reported repro: relative path, foreign cwd, virtual session -------


def test_relative_read_resolves_against_session_cwd_not_process(virtual_backend):
    """Process cwd is somewhere else; the session cwd must win."""
    from code_puppy.tools.file_operations import _read_file

    with paths.set_working_directory("/work/proj"):
        out = _read_file(None, "pkg/mod.py")
    assert out.error is None
    assert "VALUE = 1" in out.content


def test_relative_read_with_dotdot_and_backslashes(virtual_backend):
    from code_puppy.tools.file_operations import _read_file

    with paths.set_working_directory("/work/proj/pkg"):
        out = _read_file(None, "..\\main.py")
    assert out.error is None
    assert "print('hi')" in out.content


def test_relative_write_hits_backend_not_native_disk(virtual_backend, tmp_path, monkeypatch):
    """A relative create_file lands in the virtual FS at the session path."""
    from code_puppy.tools.file_modifications import write_to_file

    monkeypatch.chdir(tmp_path)  # process cwd must be irrelevant
    with paths.set_working_directory("/work/proj"):
        res = write_to_file(None, "pkg/new.py", "NEW = 1\n", True)
    assert res.get("success") is True, res
    assert virtual_backend.is_file("/work/proj/pkg/new.py")
    assert not os.path.exists(tmp_path / "pkg" / "new.py")


def test_relative_list_and_grep_use_session_cwd(virtual_backend):
    from code_puppy.tools.file_operations import _grep, _list_files

    with paths.set_working_directory("/work/proj"):
        listing = _list_files(None, ".", recursive=True)
        grep_out = _grep(None, "VALUE", ".")
    assert listing.error is None and "mod.py" in listing.content
    assert grep_out.error is None
    assert any(m.file_path == "/work/proj/pkg/mod.py" for m in grep_out.matches)


def test_slash_command_needs_no_fs_but_plain_prompt_does(virtual_backend, session_cwd):
    """``/help`` bypasses file I/O; ``help`` (agent turn) must not crash.

    Regression shape of the screenshot: slash commands return from the
    command handler without touching the filesystem, while an ordinary
    prompt reaches the tools -- which previously handed the backend a
    relative native path. Pin both halves: command dispatch is untouched,
    and the ordinary-prompt tool path absolutizes at the boundary.
    """
    from code_puppy.command_line.attachments import parse_prompt_attachments
    from code_puppy.tools.file_operations import _read_file

    # /help: attachment parser leaves it a command-shaped prompt, no FS hit.
    processed = parse_prompt_attachments("/help")
    assert processed.prompt == "/help"
    assert processed.attachments == []

    # help: ordinary prompt -> tool call with a relative path -> boundary
    # absolutizes against the session cwd; strict backend accepts it.
    out = _read_file(None, "main.py")
    assert out.error is None and "print('hi')" in out.content


def test_backend_still_rejects_relative_paths_directly(virtual_backend):
    """The fix normalizes at the boundary; it does NOT weaken validation."""
    with pytest.raises(ValueError, match="must be absolute"):
        virtual_backend.read_text_file("pkg/mod.py")
    with pytest.raises(ValueError, match="must be absolute"):
        fs_access.read_text("pkg/mod.py")


def test_undo_resolves_relative_path_via_boundary(virtual_backend, session_cwd):
    from code_puppy.undo_manager import UndoManager

    UndoManager()._instance.history.clear()
    UndoManager().record_change("main.py", "replace_in_file")
    change = UndoManager()._instance.history[-1]
    assert change.file_path == "/work/proj/main.py"
    assert change.original_content == "print('hi')\n"


# --- boundary unit behavior --------------------------------------------------


def test_resolve_tool_path_virtual_posix(virtual_backend, session_cwd):
    assert paths.resolve_tool_path("pkg/mod.py") == "/work/proj/pkg/mod.py"
    assert paths.resolve_tool_path("./pkg/mod.py") == "/work/proj/pkg/mod.py"
    assert paths.resolve_tool_path("../shared/x.py") == "/work/shared/x.py"
    assert paths.resolve_tool_path("/abs/x.py") == "/abs/x.py"
    # Windows separators from the model become POSIX separators.
    assert paths.resolve_tool_path("pkg\\mod.py") == "/work/proj/pkg/mod.py"
    # A bare command word is a relative virtual path, not a native one.
    assert paths.resolve_tool_path("help") == "/work/proj/help"


def test_resolve_tool_path_native_fallback(tmp_path, monkeypatch):
    """No backend: native semantics against the active working directory."""
    monkeypatch.chdir(tmp_path)
    assert paths.resolve_tool_path("rel.py") == os.path.join(str(tmp_path), "rel.py")
    abs_path = str(tmp_path / "a.py")
    assert paths.resolve_tool_path(abs_path) == abs_path


def test_posix_normalizer_host_independent():
    assert paths.normalize_posix_path("a/./b/../c", base="/x") == "/x/a/c"
    assert paths.normalize_posix_path("/a//b/") == "/a/b"
    assert paths.normalize_posix_path("../../up", base="/a/b") == "/up"
    assert paths.normalize_posix_path("") == posixpath.normpath(
        paths.get_working_directory()
    )


def test_windows_normalizer_host_independent():
    # ntpath semantics, verified on any host OS (incl. Linux/Android CI).
    assert paths.normalize_windows_path("pkg\\mod.py", base=r"C:\work\proj") == (
        "C:\\work\\proj\\pkg\\mod.py"
    )
    assert paths.normalize_windows_path("C:/work/x.py", base=r"D:\base") == (
        "C:\\work\\x.py"
    )
    assert paths.normalize_windows_path(r"\\srv\share\f.py", base=r"C:\b") == (
        r"\\srv\share\f.py"
    )
    assert paths.normalize_windows_path("..\\up.py", base=r"C:\a\b") == r"C:\a\up.py"
    # Cross-check against ntpath itself (no host dependence).
    assert paths.normalize_windows_path("a\\b", base="C:\\x") == ntpath.normpath(
        ntpath.join("C:\\x", "a\\b")
    )


def test_windows_flavored_backend_uses_ntpath():
    class WinBackend(StrictVirtualBackend):
        path_flavor = "windows"

    backend = WinBackend()
    io_backends.set_filesystem_backend(backend)
    token = paths.set_working_directory(r"C:\work\proj")
    try:
        assert paths.resolve_tool_path("pkg\\mod.py") == r"C:\work\proj\pkg\mod.py"
        assert paths.resolve_tool_path("C:/abs/x.py") == r"C:\abs\x.py"
        assert paths.join_tool_path(r"C:\work", "f.py") == r"C:\work\f.py"
    finally:
        paths.reset_working_directory(token)
        io_backends.set_filesystem_backend(None)


def test_working_directory_contextvar_isolation():
    outer = paths.set_working_directory("/outer")
    try:
        assert paths.get_working_directory() == "/outer"
        inner = paths.set_working_directory("/inner")
        try:
            assert paths.get_working_directory() == "/inner"
        finally:
            paths.reset_working_directory(inner)
        assert paths.get_working_directory() == "/outer"
    finally:
        paths.reset_working_directory(outer)
    assert paths.get_working_directory() == os.getcwd()


def test_write_project_file_encodes_at_boundary(virtual_backend, session_cwd):
    from code_puppy.tools.common import write_project_file

    with pytest.raises(ValueError, match="UTF-8 only"):
        write_project_file("x.py", "hi", encoding="latin-1")
    write_project_file("pkg/via_helper.py", "V = 2\n")
    assert virtual_backend.read_text_file("/work/proj/pkg/via_helper.py") == "V = 2\n"


# --- Android/Termux launch shape: absolute native home prefix ----------------


def test_android_native_absolute_paths_pass_through(tmp_path, monkeypatch):
    """Termux home (``/data/data/com.termux/files/home``) stays native-absolute."""
    home = tmp_path / "home"
    home.mkdir()
    filename = "note.txt"
    (home / filename).write_text("android\n")

    monkeypatch.chdir(tmp_path)  # launch from another directory
    from code_puppy.tools.file_operations import _read_file

    out = _read_file(None, str(home / filename))
    assert out.error is None and "android" in out.content
    # Relative native path resolves against process cwd (no session override).
    out_rel = _read_file(None, os.path.join("home", filename))
    assert out_rel.error is None and "android" in out_rel.content
