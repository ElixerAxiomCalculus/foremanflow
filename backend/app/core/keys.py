from __future__ import annotations

import os
import subprocess
import threading
import uuid
from functools import lru_cache
from pathlib import Path

from app.core.errors import InvalidField, Unavailable

_lock = threading.Lock()


def clean(value: str, name: str) -> str:
    """Refuse what could add a line to the file or be read as something else; the value is never repeated."""
    value = value.strip()
    if not value.isprintable() or "${" in value or len(value) > 500:
        raise InvalidField("This value has characters that cannot be saved", field=name)
    return value


def quoted(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def name_of(line: str) -> str:
    return line.partition("=")[0].removeprefix("export ").strip().upper()


def changed(text: str, values: dict[str, str | None]) -> str:
    """The text with new values; every other line stays as it is, and None removes a line."""
    left = {name.upper(): value for name, value in values.items()}
    out = []
    for line in text.splitlines():
        name = name_of(line)
        if "=" in line and name in {n.upper() for n in values}:
            value = left.pop(name, None)
            if value is not None:
                out.append(f"{name}={quoted(value)}")
        else:
            out.append(line)
    out += [f"{name}={quoted(value)}" for name, value in left.items() if value is not None]
    return "\n".join(out) + "\n"


@lru_cache
def user_sid() -> str:
    tool = Path(os.environ["SYSTEMROOT"]) / "System32" / "whoami.exe"
    done = subprocess.run([tool, "/user", "/fo", "csv", "/nh"], capture_output=True, check=True, creationflags=HIDDEN)
    return done.stdout.decode("ascii", "replace").strip().rsplit(",", 1)[1].strip('"')


HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def only_for_me(path: Path) -> None:
    """Take every right away except those of the current Windows user."""
    if os.name != "nt":
        path.chmod(0o600)
        return
    tool = Path(os.environ["SYSTEMROOT"]) / "System32" / "icacls.exe"
    try:
        subprocess.run(
            [tool, path, "/inheritance:r", "/grant:r", f"*{user_sid()}:F"],
            capture_output=True,
            check=True,
            creationflags=HIDDEN,
        )
    except (OSError, subprocess.CalledProcessError, IndexError) as error:
        raise Unavailable("The key file could not be protected, so nothing was saved") from error


def save(path: Path, values: dict[str, str | None]) -> None:
    """Write the whole file beside the old one and swap them in one move."""
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        old = path.read_text(encoding="utf-8-sig") if path.exists() else ""
        partial = path.with_name(f"{path.name}.{uuid.uuid4().hex}.part")
        try:
            partial.touch()
            only_for_me(partial)
            with partial.open("w", encoding="utf-8", newline="\n") as file:
                file.write(changed(old, values))
                file.flush()
                os.fsync(file.fileno())
            partial.replace(path)
        except OSError as error:
            raise Unavailable("The key file could not be written, so nothing was saved") from error
        finally:
            partial.unlink(missing_ok=True)
