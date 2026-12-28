from __future__ import annotations

import time
import uuid
from pathlib import Path

from app.core.hashing import sha256_bytes
from app.core.settings import Settings


def raw_path(settings: Settings, sha256: str) -> Path:
    """Folder layout: raw/ab/abcdef..."""
    if len(sha256) != 64 or not all(c in "0123456789abcdef" for c in sha256):
        raise ValueError("not a SHA-256 name")
    return settings.data_path / "raw" / sha256[:2] / sha256


def save_raw(settings: Settings, data: bytes) -> str:
    """Store bytes once under their own hash."""
    name = sha256_bytes(data)
    path = raw_path(settings, name)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        # Two uploads of one file may arrive together, so each writes its own part.
        partial = path.with_name(f"{name[:12]}-{uuid.uuid4().hex}.part")
        partial.write_bytes(data)
        try:
            move(partial, path)
        finally:
            partial.unlink(missing_ok=True)
    return name


def move(partial: Path, path: Path, tries: int = 20) -> None:
    """Windows refuses to replace a file that another program holds open for a moment."""
    for attempt in range(tries):
        try:
            partial.replace(path)
            return
        except PermissionError:
            if path.exists():
                return
            if attempt == tries - 1:
                raise
            time.sleep(0.05)


def read_raw(settings: Settings, sha256: str) -> bytes:
    return raw_path(settings, sha256).read_bytes()
