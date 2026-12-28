"""Fetches the pinned models with progress, and checks every byte. Prints one JSON object a line.

python -m app.fetch models | repair | qwen | ollama <folder>
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import shutil
import ssl
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from app.core.settings import BACKEND_ROOT, Settings, get_settings

HUB = "https://huggingface.co"
OLLAMA_SETUP = "https://ollama.com/download/OllamaSetup.exe"
BLOCK = 2**20
TRIES = 5
SPARE = 10**9
MESSAGES = {
    "offline": "The internet connection was lost. What is already here stays; go on when the connection is back.",
    "refused": "The server did not give the file. A company proxy or a filter may stop it.",
    "disk_full": "The disk is full. Free some space, then go on.",
    "blocked": "Windows did not let a file be written. A virus scanner may hold it. Try again.",
    "damaged": "A file arrived damaged twice. Try again, or use another connection.",
    "ollama_off": "Ollama does not answer. Start it, then go on.",
    "signature": "The installer has no valid signature of Ollama, so it was deleted.",
}


class Fault(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(MESSAGES[code])
        self.code = code


def say(**line: Any) -> None:
    print(json.dumps(line), flush=True)


def web(**options: Any) -> httpx.Client:
    """Certificates of Windows and the proxy of the computer, as a company network needs them."""
    context = ssl.create_default_context()
    limits = httpx.Timeout(30, read=60)
    return httpx.Client(verify=context, follow_redirects=True, timeout=limits, trust_env=True, **options)


def digest_of(path: Path, step: Callable[[int], None] = lambda _: None) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as file:
        while block := file.read(BLOCK):
            sha.update(block)
            step(len(block))
    return sha.hexdigest()


def disk_fault(error: OSError) -> Fault:
    full = error.errno == errno.ENOSPC or getattr(error, "winerror", 0) in (39, 112)
    return Fault("disk_full" if full else "blocked")


def receive(client: httpx.Client, url: str, partial: Path, size: int, step: Callable[[int], None]) -> None:
    """One request that goes on where the partial file ends."""
    have = partial.stat().st_size if partial.exists() else 0
    if have > size:
        partial.unlink()
        have = 0
    if size and have == size:
        return
    with client.stream("GET", url, headers={"Range": f"bytes={have}-"} if have else {}) as reply:
        if reply.status_code in (401, 403, 404, 407, 451):
            raise Fault("refused")
        reply.raise_for_status()
        # A server that ignores the range sends the file from its beginning.
        if have and reply.status_code != 206:
            step(-have)
            have = 0
        with partial.open("ab" if have else "wb") as file:
            for block in reply.iter_bytes(BLOCK):
                file.write(block)
                step(len(block))


def download(client: httpx.Client, url: str, target: Path, size: int, sha: str, step: Callable[[int], None]) -> None:
    """Repeats after a lost connection; the file gets its name only after its checksum fits."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{target.name}.part")
    damaged = lost = 0
    if partial.exists():
        step(min(partial.stat().st_size, size))
    while True:
        try:
            receive(client, url, partial, size, step)
            if partial.stat().st_size == size and digest_of(partial) == sha:
                partial.replace(target)
                return
            if partial.stat().st_size < size:
                raise httpx.ReadError("the file is not complete")
        except OSError as error:
            raise disk_fault(error) from error
        except httpx.HTTPError as error:
            lost += 1
            if lost >= TRIES:
                raise Fault("offline") from error
            time.sleep(min(2**lost, 20) * WAIT)
            continue
        step(-partial.stat().st_size)
        partial.unlink()
        damaged += 1
        if damaged == 2:
            raise Fault("damaged")


WAIT = 1.0


def lock() -> list[dict[str, Any]]:
    text = (BACKEND_ROOT / "config" / "models.lock.json").read_text(encoding="utf-8")
    return list(json.loads(text)["models"])


def folder_of(home: Path, model: dict[str, Any], table: dict[str, Any]) -> Path:
    """The layout in which the libraries look for a model without asking the network."""
    name = model["name"]
    if name in {m["name"] for m in table["layout_models"].values()}:
        return home / "docling" / name.replace("/", "--")
    if name == table["small_models"]["entities"]["base"]["name"]:
        return home / "entities" / "base"
    return home / "hub" / f"models--{name.replace('/', '--')}" / "snapshots" / model["revision"]


def point_to_base(home: Path) -> None:
    """The library wants a full path, which is wrong once the models folder has moved."""
    file, base = home / "entities" / "model" / "gliner_config.json", str(home / "entities" / "base")
    settings = json.loads(file.read_text(encoding="utf-8"))
    if settings.get("model_name") != base:
        file.write_text(json.dumps(settings | {"model_name": base}), encoding="utf-8")


def join_entity_model(home: Path, table: dict[str, Any]) -> None:
    """One folder that loads offline: the weights, and the base model's settings and word list."""
    row = table["small_models"]["entities"]
    source = home / "hub" / f"models--{row['name'].replace('/', '--')}" / "snapshots" / row["revision"]
    folder = home / "entities" / "model"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source / "gliner_config.json", folder / "gliner_config.json")
    point_to_base(home)
    weights, original = folder / "model.safetensors", (source / "model.safetensors").resolve()
    if weights.exists() and weights.samefile(original):
        return
    weights.unlink(missing_ok=True)
    try:
        os.link(original, weights)
    except OSError:
        shutil.copyfile(original, weights)


class Progress:
    """Tells the bytes on their way, not more than a few times a second."""

    def __init__(self, total: int) -> None:
        self.total, self.done, self.told = total, 0, 0.0

    def step(self, size: int) -> None:
        self.done += size
        if time.monotonic() - self.told > 0.25:
            self.tell()

    def tell(self, state: str = "loading") -> None:
        self.told = time.monotonic()
        say(state=state, done=self.done, total=self.total)


def fetch_models(settings: Settings, again: bool = False) -> None:
    """Every file that is missing or was never checked; with `again` every file is read once more."""
    from app.core.config import read_yaml

    home = settings.resolve(settings.hf_home)
    home.mkdir(parents=True, exist_ok=True)
    table = read_yaml(settings.config_dir / "models.yaml")
    models = lock()
    checked_file = home / "checked.json"
    try:
        checked: dict[str, Any] = {} if again else json.loads(checked_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        checked = {}
    files = [(folder_of(home, m, table) / f["path"], m, f) for m in models for f in m["files"]]
    progress = Progress(sum(f["size"] for _, _, f in files))
    missing = []
    for path, model, file in files:
        stamp = [path.stat().st_size, path.stat().st_mtime_ns] if path.exists() else None
        if stamp and stamp[0] == file["size"]:
            progress.tell("checking")
            if checked.get(file["sha256"]) == stamp or digest_of(path) == file["sha256"]:
                checked[file["sha256"]] = stamp
                progress.step(file["size"])
                continue
        missing.append((path, model, file))
    need = sum(f["size"] - part_size(p) for p, _, f in missing)
    if need and shutil.disk_usage(home).free < need + SPARE:
        raise Fault("disk_full")
    progress.tell()
    with web() as client:
        for path, model, file in missing:
            url = f"{HUB}/{model['name']}/resolve/{model['revision']}/{file['path']}"
            download(client, url, path, file["size"], file["sha256"], progress.step)
            checked[file["sha256"]] = [path.stat().st_size, path.stat().st_mtime_ns]
            checked_file.write_text(json.dumps(checked), encoding="utf-8")
    try:
        join_entity_model(home, table)
        checked_file.write_text(json.dumps(checked), encoding="utf-8")
    except OSError as error:
        raise disk_fault(error) from error
    progress.done = progress.total
    progress.tell("checked")


def part_size(path: Path) -> int:
    partial = path.with_name(f"{path.name}.part")
    return partial.stat().st_size if partial.exists() else 0


def fetch_qwen(settings: Settings) -> None:
    """Asks the user's own Ollama for the model; Ollama checks the parts itself."""
    sizes: dict[str, tuple[int, int]] = {}
    host = settings.ollama_host.rstrip("/")
    try:
        with (
            httpx.Client(timeout=httpx.Timeout(10, read=600), trust_env=False) as client,
            client.stream("POST", f"{host}/api/pull", json={"model": settings.ollama_model}) as reply,
        ):
            reply.raise_for_status()
            progress = Progress(0)
            for line in reply.iter_lines():
                row = json.loads(line or "{}")
                if "error" in row:
                    raise Fault("offline")
                if row.get("total"):
                    sizes[row["digest"]] = (int(row.get("completed") or 0), int(row["total"]))
                progress.done = sum(d for d, _ in sizes.values())
                progress.total = sum(t for _, t in sizes.values())
                if progress.total:
                    progress.step(0)
                if row.get("status", "").startswith("verifying"):
                    progress.tell("checking")
            names = [m["name"] for m in client.get(f"{host}/api/tags").json()["models"]]
    except (httpx.ConnectError, httpx.ConnectTimeout) as error:
        raise Fault("ollama_off") from error
    except (httpx.HTTPError, ValueError, KeyError) as error:
        raise Fault("offline") from error
    if settings.ollama_model not in names:
        raise Fault("damaged")
    progress.done = progress.total
    progress.tell("checked")


def signed_by_ollama(path: Path) -> bool:
    """Windows checks the signature; the signer has to be the company Ollama."""
    tool = Path(os.environ["SYSTEMROOT"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    code = (
        "$s = Get-AuthenticodeSignature -LiteralPath $env:FF_FILE; "
        "if ($s.Status -eq 'Valid') { $s.SignerCertificate.GetNameInfo('SimpleName', $false) }"
    )
    done = subprocess.run(
        [tool, "-NoProfile", "-NonInteractive", "-Command", code],
        env=os.environ | {"FF_FILE": str(path)},
        capture_output=True,
        timeout=120,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return done.stdout.decode(errors="replace").strip() == "Ollama Inc."


def fetch_ollama(folder: Path) -> None:
    """The official installer, kept only when its signature is good."""
    folder.mkdir(parents=True, exist_ok=True)
    partial, target = folder / "OllamaSetup.exe.part", folder / "OllamaSetup.exe"
    if target.exists() and signed_by_ollama(target):
        say(ok=True, path=str(target))
        return
    lost = 0
    while True:
        try:
            with web() as client:
                head = client.head(OLLAMA_SETUP).raise_for_status()
                size = int(head.headers["content-length"])
                have = partial.stat().st_size if partial.exists() else 0
                if shutil.disk_usage(folder).free < size - have + SPARE:
                    raise Fault("disk_full")
                progress = Progress(size)
                progress.done = have
                receive(client, OLLAMA_SETUP, partial, size, progress.step)
            if partial.stat().st_size == size:
                break
        except OSError as error:
            raise disk_fault(error) from error
        except (httpx.HTTPError, KeyError) as error:
            lost += 1
            if lost >= TRIES:
                raise Fault("offline") from error
            time.sleep(min(2**lost, 20) * WAIT)
    progress.tell("checking")
    partial.replace(target)
    if not signed_by_ollama(target):
        target.unlink()
        raise Fault("signature")
    say(ok=True, path=str(target))


def main(words: list[str]) -> int:
    settings = get_settings()
    try:
        if words[0] == "ollama":
            fetch_ollama(Path(words[1]))
            return 0
        if words[0] == "qwen":
            fetch_qwen(settings)
        else:
            fetch_models(settings, again=words[0] == "repair")
    except Fault as error:
        say(error=error.code, message=str(error))
        return 1
    say(ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
