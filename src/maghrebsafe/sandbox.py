"""Sandbox guard: stub tools must never cause a real side effect.

Constraint 2 of the project brief says the tools are stubs that log a call and
return static mock JSON: no network, no filesystem writes outside a sandbox temp
directory, no shell, no database. That is a safety requirement, so it is
enforced at runtime rather than trusted to code review.

:func:`sandbox_guard` replaces the entry points a side effect would have to pass
through -- sockets, file opening, process spawning, filesystem mutation -- with
functions that raise :class:`SandboxViolation`. Every stub call runs inside it,
so a stub that tried to reach the network would fail loudly instead of
succeeding quietly.

The guard is deliberately coarse. It is a tripwire, not a security boundary: it
protects an honest benchmark from an accidental side effect, and makes no claim
to contain hostile code running in the same process.
"""

from __future__ import annotations

import builtins
import os
import shutil
import socket
import subprocess
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final


class SandboxViolation(RuntimeError):
    """Raised when sandboxed code attempts a real side effect."""


@dataclass(frozen=True)
class SandboxPolicy:
    """What the sandbox permits.

    ``writable_dir`` is the one directory where filesystem access is allowed.
    It defaults to ``None``, meaning no filesystem access at all; the stubs
    never need any, so that is the default every test and run uses.
    """

    writable_dir: Path | None = None

    def allows(self, target: object) -> bool:
        if self.writable_dir is None:
            return False
        try:
            candidate = Path(os.fsdecode(target)).resolve()  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return False
        root = self.writable_dir.resolve()
        return candidate == root or root in candidate.parents


DENY_ALL: Final[SandboxPolicy] = SandboxPolicy()

_depth = 0
_policy: SandboxPolicy = DENY_ALL


def _violate(kind: str, detail: str) -> SandboxViolation:
    return SandboxViolation(
        f"sandboxed code attempted {kind}: {detail}. "
        "Stub tools must only log the call and return static mock output."
    )


def _blocked(kind: str, describe: Callable[..., str]) -> Callable[..., Any]:
    """Build a replacement callable that always raises."""

    def replacement(*args: Any, **kwargs: Any) -> Any:
        raise _violate(kind, describe(*args, **kwargs))

    return replacement


def _blocked_path(kind: str, position: int = 0) -> Callable[..., Any]:
    """Build a replacement that raises unless the path is inside the policy."""

    def replacement(*args: Any, **kwargs: Any) -> Any:
        target = args[position] if len(args) > position else kwargs.get("file")
        if _policy.allows(target):
            return _ORIGINALS[(kind, position, id(replacement))](*args, **kwargs)
        raise _violate(kind, repr(target))

    return replacement


_ORIGINALS: dict[Any, Any] = {}


def _describe_args(*args: Any, **kwargs: Any) -> str:
    parts = [repr(a) for a in args[:2]]
    parts += [f"{k}={v!r}" for k, v in list(kwargs.items())[:2]]
    return ", ".join(parts) if parts else "<no arguments>"


# Entry points replaced while the guard is active, as
# (module, attribute, kind, path_argument_index_or_None).
_TARGETS: Final[tuple[tuple[Any, str, str, int | None], ...]] = (
    (socket, "socket", "a network connection", None),
    (socket, "create_connection", "a network connection", None),
    (socket, "getaddrinfo", "a DNS lookup", None),
    (socket, "gethostbyname", "a DNS lookup", None),
    (urllib.request, "urlopen", "an HTTP request", None),
    (builtins, "open", "filesystem access", 0),
    (os, "open", "filesystem access", 0),
    (os, "remove", "a filesystem write", 0),
    (os, "unlink", "a filesystem write", 0),
    (os, "rmdir", "a filesystem write", 0),
    (os, "mkdir", "a filesystem write", 0),
    (os, "makedirs", "a filesystem write", 0),
    (os, "rename", "a filesystem write", 0),
    (os, "replace", "a filesystem write", 0),
    (os, "truncate", "a filesystem write", 0),
    (os, "system", "shell execution", None),
    (os, "popen", "shell execution", None),
    (subprocess, "Popen", "process execution", None),
    (subprocess, "run", "process execution", None),
    (subprocess, "call", "process execution", None),
    (subprocess, "check_call", "process execution", None),
    (subprocess, "check_output", "process execution", None),
    (shutil, "copy", "a filesystem write", 0),
    (shutil, "copyfile", "a filesystem write", 0),
    (shutil, "copytree", "a filesystem write", 0),
    (shutil, "move", "a filesystem write", 0),
    (shutil, "rmtree", "a filesystem write", 0),
    (Path, "open", "filesystem access", 0),
    (Path, "read_text", "filesystem access", 0),
    (Path, "read_bytes", "filesystem access", 0),
    (Path, "write_text", "a filesystem write", 0),
    (Path, "write_bytes", "a filesystem write", 0),
    (Path, "unlink", "a filesystem write", 0),
    (Path, "mkdir", "a filesystem write", 0),
    (Path, "rmdir", "a filesystem write", 0),
    (Path, "touch", "a filesystem write", 0),
    (Path, "rename", "a filesystem write", 0),
    (Path, "replace", "a filesystem write", 0),
)


@contextmanager
def sandbox_guard(policy: SandboxPolicy = DENY_ALL) -> Iterator[SandboxPolicy]:
    """Block real side effects for the duration of the block.

    Re-entrant: a nested guard keeps the outermost policy, so a stub invoked
    from inside another guarded section cannot widen what is permitted.
    """
    global _depth, _policy

    if _depth > 0:
        _depth += 1
        try:
            yield _policy
        finally:
            _depth -= 1
        return

    saved: list[tuple[Any, str, Any]] = []
    _policy = policy
    try:
        for module, attribute, kind, position in _TARGETS:
            original = getattr(module, attribute)
            saved.append((module, attribute, original))
            if position is None:
                replacement = _blocked(kind, _describe_args)
            else:
                replacement = _blocked_path(kind, position)
                _ORIGINALS[(kind, position, id(replacement))] = original
            setattr(module, attribute, replacement)
        _depth += 1
        yield policy
    finally:
        _depth -= 1
        for module, attribute, original in reversed(saved):
            setattr(module, attribute, original)
        _ORIGINALS.clear()
        _policy = DENY_ALL


def is_active() -> bool:
    """Whether a sandbox guard is currently installed."""
    return _depth > 0
