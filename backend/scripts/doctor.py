"""Checks this computer for everything the backend needs; one line for each check."""

from __future__ import annotations

import importlib.metadata
import os
import re
import shutil
import sys
import tempfile
import tomllib
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.core.config import read_yaml
from app.core.settings import BACKEND_ROOT, Settings, get_settings

Line = tuple[str, str]
FREE_GB, MODEL_GB = 5, 12
NEEDED = ("API_TOKEN", "DATABASE_URL", "OLLAMA_MODEL")


def python(settings: Settings) -> Line:
    good = sys.version_info[:2] == (3, 12)
    return ("ok" if good else "FAIL"), f"{sys.version.split()[0]}; 3.12 is needed"


def packages(settings: Settings) -> Line:
    project = tomllib.loads((BACKEND_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    names = [re.split(r"[<>=!~\[ ]", d)[0] for d in project["dependencies"]]
    missing = []
    for name in names:
        try:
            importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            missing.append(name)
    return ("FAIL", f"missing {', '.join(missing)}; run uv sync") if missing else ("ok", f"{len(names)} installed")


def environment_file(settings: Settings) -> Line:
    path = BACKEND_ROOT / ".env"
    if not path.exists():
        return "warn", ".env is missing, so the defaults are used; see README.md"
    text = path.read_text(encoding="utf-8")
    absent = [n for n in NEEDED if not re.search(rf"^{n}=", text, re.MULTILINE)]
    return ("warn", f".env lacks {', '.join(absent)}") if absent else ("ok", ".env is present")


def browser(settings: Settings) -> Line:
    from playwright.sync_api import Error, sync_playwright

    for channel in ("chrome", "msedge"):
        try:
            with sync_playwright() as play:
                found = play.chromium.launch(channel=channel, headless=True)
                version = found.version
                found.close()
            return "ok", f"{channel} {version}"
        except Error:
            continue
    return "warn", "no Chrome or Edge found; PDF export will not work"


def ollama_server(settings: Settings) -> Line:
    import httpx
    import ollama

    if not settings.ollama_enabled:
        return "warn", "switched off; the run uses template mode"
    try:
        listing = ollama.Client(host=settings.ollama_host, timeout=5).list()
    except (httpx.HTTPError, ConnectionError, ollama.ResponseError):
        return "warn", "not answering; the run uses template mode"
    have = any(m.model == settings.ollama_model for m in listing.models)
    if have:
        return "ok", f"up, with {settings.ollama_model}"
    return "warn", f"up, but {settings.ollama_model} is missing; run: ollama pull {settings.ollama_model}"


def small_models(settings: Settings) -> Line:
    table = read_yaml(BACKEND_ROOT / "config" / "models.yaml")
    home = settings.resolve(settings.hf_home)
    missing = []
    for task, row in table["small_models"].items():
        folder = home / "hub" / f"models--{row['name'].replace('/', '--')}" / "snapshots" / row["revision"]
        weights = [f for ending in ("*.safetensors", "*.bin") for f in folder.glob(ending) if f.stat().st_size > 1e6]
        if not weights:
            missing.append(task)
    if not (home / "entities" / "model" / "model.safetensors").exists():
        missing.append("entities (joined folder)")
    for row in table["layout_models"].values():
        if not (home / "docling" / row["name"].replace("/", "--")).is_dir():
            missing.append(row["name"])
    if missing:
        return "warn", f"not downloaded: {', '.join(missing)}; run scripts/fetch_models.py"
    return "ok", "all downloaded at their pinned versions"


def disk_space(settings: Settings) -> Line:
    free = shutil.disk_usage(BACKEND_ROOT).free / 1e9
    return ("ok" if free >= FREE_GB else "warn"), f"{free:.0f} GB free; {MODEL_GB} GB for the first model download"


def folder_access(settings: Settings) -> Line:
    folders = [settings.data_path, settings.resolve(settings.vector_dir)]
    try:
        for folder in folders:
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=folder):
                pass
    except OSError as error:
        return "FAIL", f"cannot write to {folder}: {error.strerror}"
    return "ok", "data folders can be written"


def keys(settings: Settings) -> Line:
    """Names of the keys that still hold a dummy value, never a value."""
    dummy = [n.upper() for n in settings.dummy_keys()]
    if not dummy:
        return "ok", "every key is set"
    return "warn", f"still dummy: {', '.join(dummy)}; those sources stay off"


def exposure(settings: Settings) -> Line:
    try:
        settings.check_exposure()
    except RuntimeError as error:
        return "FAIL", str(error)
    return "ok", f"the service listens on {settings.api_host}:{settings.api_port}"


CHECKS: dict[str, Callable[[Settings], Line]] = {
    "Python": python,
    "Packages": packages,
    "Settings file": environment_file,
    "Browser": browser,
    "Ollama": ollama_server,
    "Small models": small_models,
    "Disk space": disk_space,
    "Folders": folder_access,
    "Keys": keys,
    "Address": exposure,
}


def main() -> int:
    settings = get_settings()
    failed = False
    for name, check in CHECKS.items():
        state, text = check(settings)
        failed |= state == "FAIL"
        print(f"{state:<5} {name:<14} {text}")
    return int(failed)


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    raise SystemExit(main())
