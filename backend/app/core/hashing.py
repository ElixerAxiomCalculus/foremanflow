from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def stable_hash(value: Any) -> str:
    """Hash of any JSON-like value, independent of key order."""
    return sha256_bytes(json.dumps(value, sort_keys=True, default=str, ensure_ascii=False).encode("utf-8"))
