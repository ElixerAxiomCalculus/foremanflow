"""Saves everything of the user in one ZIP file. The app shell starts it: python -m app.data <file>"""

from __future__ import annotations

import sys
import tempfile
import zipfile
from pathlib import Path

from app.core.settings import Settings, get_settings
from app.repository.db.migrations import copy

# Keys, the window's own storage, logs and copies are left out.
LEFT_OUT = {"page", "logs", "cache", "backups", "models"}


def export_all(settings: Settings, target: Path) -> int:
    """The databases are copied whole, also while the service works with them."""
    partial = target.with_name(f"{target.name}.part")
    names = {p.name for p in settings.databases}
    count = 0
    try:
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as out, tempfile.TemporaryDirectory() as spare:
            for file in settings.databases:
                if file.exists():
                    copy(file, Path(spare) / file.name)
                    out.write(Path(spare) / file.name, file.name)
                    count += 1
            for path in sorted(settings.data_path.rglob("*")):
                part = path.relative_to(settings.data_path)
                held = part.parts[0] in LEFT_OUT or part.name.startswith((".", *names)) or part.name == "app.json"
                if path.is_file() and not held:
                    out.write(path, part)
                    count += 1
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return count


if __name__ == "__main__":
    print(export_all(get_settings(), Path(sys.argv[1])))
