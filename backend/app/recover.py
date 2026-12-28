"""Puts a backup back in place. The app shell starts it: python -m app.recover [update]"""

from __future__ import annotations

import sys

from app.core.settings import get_settings
from app.repository.db.migrations import backups, restore, sound, version_of


def main(kind: str = "") -> int:
    """The newest backup that can be read, or with `update` the state from before the last migration."""
    settings = get_settings()
    name = settings.store_file.name
    for backup in backups(settings.backup_dir, kind):
        if not sound(backup / name):
            continue
        # A database that the update did not change keeps everything written since.
        if kind and version_of(settings.store_file) <= version_of(backup / name):
            return 1
        restore(backup, settings.databases)
        print(backup.name.split("-", 1)[1][:13])
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:2]))
