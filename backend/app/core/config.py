from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def read_yaml(path: Path) -> Any:
    """Safe load with the fast C parser."""
    return yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.CSafeLoader)


class Config:
    """Read-only access to the YAML files in config/."""

    def __init__(self, root: Path, overrides: dict[str, Any] | None = None) -> None:
        self.root = root
        self._cache: dict[str, Any] = dict(overrides or {})

    def load(self, name: str) -> Any:
        if name not in self._cache:
            self._cache[name] = read_yaml(self.root / f"{name}.yaml")
        return self._cache[name]

    def get(self, name: str, *keys: str, default: Any = None) -> Any:
        node = self.load(name)
        for key in keys:
            if not isinstance(node, dict) or key not in node:
                return default
            node = node[key]
        return node
