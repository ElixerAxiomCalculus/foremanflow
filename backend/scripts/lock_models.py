"""Writes config/models.lock.json: every file of the pinned models with its size and SHA-256.

Only needed after a change of a revision in config/models.yaml.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import read_yaml
from app.core.settings import BACKEND_ROOT
from app.fetch import HUB

SKIP = ["onnx/*", "*.onnx", "*.msgpack", "*.h5", "imgs/*", "*.jpg", "*.png", "openvino/*", ".gitattributes"]
BASE = ["config.json", "tokenizer_config.json", "spm.model"]


def described(client: httpx.Client, name: str, revision: str, only: list[str] | None = None) -> dict[str, Any]:
    rows = (
        client.get(f"{HUB}/api/models/{name}/tree/{revision}", params={"recursive": "true"}).raise_for_status().json()
    )
    rows = [r for r in rows if r["type"] == "file"]
    safe = any(r["path"].endswith(".safetensors") for r in rows)
    skip = [*SKIP, "pytorch_model.bin"] if safe else SKIP
    files = []
    for row in rows:
        path = row["path"]
        if (only and path not in only) or any(fnmatch.fnmatch(path, s) for s in skip):
            continue
        if "lfs" in row:
            digest = row["lfs"]["oid"]
        else:
            body = client.get(f"{HUB}/{name}/resolve/{revision}/{path}").raise_for_status().content
            digest = hashlib.sha256(body).hexdigest()
        files.append({"path": path, "size": row["size"], "sha256": digest})
    return {"name": name, "revision": revision, "files": files}


def main() -> None:
    table = read_yaml(BACKEND_ROOT / "config" / "models.yaml")
    small, layout = table["small_models"], table["layout_models"]
    with httpx.Client(follow_redirects=True, timeout=60) as client, ThreadPoolExecutor(4) as pool:
        jobs = [(row["name"], row["revision"], None) for row in (*small.values(), *layout.values())]
        jobs.append((small["entities"]["base"]["name"], small["entities"]["base"]["revision"], BASE))
        found = list(pool.map(lambda j: described(client, *j), jobs))
    text = json.dumps({"models": found}, indent=1)
    (BACKEND_ROOT / "config" / "models.lock.json").write_text(text + "\n", encoding="utf-8", newline="\n")
    for m in found:
        print(f"{m['name']}: {len(m['files'])} files, {sum(f['size'] for f in m['files']) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
