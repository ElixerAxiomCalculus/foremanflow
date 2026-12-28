from __future__ import annotations

import os
from pathlib import Path

from app.core.errors import Unavailable

PLACES = {"chrome": "Google/Chrome/Application/chrome.exe", "msedge": "Microsoft/Edge/Application/msedge.exe"}
ROOTS = ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")


def installed_browser() -> str:
    """Chrome when it is there, else Edge, which comes with Windows."""
    for channel, place in PLACES.items():
        if any((Path(os.environ[root]) / place).exists() for root in ROOTS if os.environ.get(root)):
            return channel
    raise Unavailable("neither Chrome nor Edge is installed")
