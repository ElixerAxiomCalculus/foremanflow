"""Download the pinned small models once, or check them again with `--repair`."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.fetch import main

if __name__ == "__main__":
    raise SystemExit(main(["repair" if "--repair" in sys.argv else "models"]))
