"""Downloads that break, resume, arrive damaged or meet a full disk; the server is on this computer."""

import hashlib
import json
import threading
from collections import namedtuple
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from app import fetch
from app.fetch import Fault, download, fetch_models, fetch_qwen
from tests.conftest import make_settings

DATA = bytes(range(256)) * 20_000
SHA = hashlib.sha256(DATA).hexdigest()


class Shop(BaseHTTPRequestHandler):
    """Hands out DATA, with the faults that a test asks for."""

    faults: list[str] = []
    asked: list[str | None] = []

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.asked.append(self.headers.get("Range"))
        fault = self.faults.pop(0) if self.faults else ""
        if fault == "refuse":
            return self.send_error(403)
        if fault == "busy":
            return self.send_error(503)
        have = int((self.headers.get("Range") or "bytes=0-")[6:-1]) if fault != "whole" else 0
        body = DATA[have:]
        if fault == "damage":
            body = body[:-1] + b"x"
        self.send_response(206 if have else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body[: len(body) // 2] if fault == "cut" else body)


@pytest.fixture
def shop(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Shop)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Shop.faults, Shop.asked = [], []
    monkeypatch.setattr(fetch, "WAIT", 0.0)
    monkeypatch.setattr(fetch, "HUB", f"http://127.0.0.1:{server.server_port}")
    yield Shop
    server.shutdown()


def get(tmp_path, target="file.bin"):
    seen = []
    with httpx.Client(trust_env=False) as client:
        download(client, f"{fetch.HUB}/x", tmp_path / target, len(DATA), SHA, seen.append)
    assert (tmp_path / target).read_bytes() == DATA and not list(tmp_path.glob("*.part"))
    return sum(seen)


def test_a_cut_line_goes_on_where_it_stopped(tmp_path, shop):
    shop.faults = ["cut", "busy", "cut"]
    assert get(tmp_path) == len(DATA)
    assert shop.asked[0] is None and shop.asked[1] == shop.asked[2] and shop.asked[3] != shop.asked[1]


def test_a_restart_of_the_app_keeps_the_part(tmp_path, shop):
    (tmp_path / "file.bin.part").write_bytes(DATA[:1_000_000])
    assert get(tmp_path) == len(DATA) and shop.asked == ["bytes=1000000-"]


def test_a_server_without_ranges_starts_again(tmp_path, shop):
    (tmp_path / "file.bin.part").write_bytes(DATA[:1_000_000])
    shop.faults = ["whole"]
    assert get(tmp_path) == len(DATA)


def test_a_damaged_file_is_fetched_once_more_and_then_refused(tmp_path, shop):
    shop.faults = ["damage"]
    assert get(tmp_path) == len(DATA)
    shop.faults = ["damage", "damage"]
    with pytest.raises(Fault) as found:
        get(tmp_path, "other.bin")
    assert found.value.code == "damaged" and not (tmp_path / "other.bin").exists()


@pytest.mark.parametrize(("faults", "code"), [(["busy"] * 5, "offline"), (["refuse"], "refused")])
def test_faults_have_plain_names(tmp_path, shop, faults, code):
    shop.faults = faults
    with pytest.raises(Fault) as found:
        get(tmp_path)
    assert found.value.code == code


@pytest.fixture
def pins(tmp_path, monkeypatch):
    """Two small pretend models in the places of the real ones."""
    settings = make_settings(tmp_path, hf_home=tmp_path / "models")
    from app.core.config import read_yaml

    row = read_yaml(settings.config_dir / "models.yaml")["small_models"]["entities"]
    file = {"path": "model.safetensors", "size": len(DATA), "sha256": SHA}
    models = [
        {"name": row["name"], "revision": row["revision"], "files": [file]},
        {"name": "docling-project/docling-models", "revision": "r", "files": [{**file, "path": "a/b.bin"}]},
    ]
    monkeypatch.setattr(fetch, "lock", lambda: models)
    monkeypatch.setattr(fetch, "web", lambda: httpx.Client(trust_env=False))
    source = tmp_path / "models" / "hub" / f"models--{row['name'].replace('/', '--')}" / "snapshots" / row["revision"]
    source.mkdir(parents=True)
    (source / "gliner_config.json").write_text("{}")
    return settings


def lines(capsys):
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def test_models_are_fetched_once_and_repaired(pins, shop, capsys):
    fetch_models(pins)
    told = lines(capsys)
    assert told[-1] == {"state": "checked", "done": 2 * len(DATA), "total": 2 * len(DATA)} and len(shop.asked) == 2
    fetch_models(pins)
    assert len(shop.asked) == 2
    broken = pins.hf_home / "docling" / "docling-project--docling-models" / "a" / "b.bin"
    broken.write_bytes(b"x" * len(DATA))
    fetch_models(pins, again=True)
    assert broken.read_bytes() == DATA and len(shop.asked) == 3
    assert (pins.hf_home / "entities" / "model" / "model.safetensors").read_bytes() == DATA


def test_the_models_folder_may_move(pins, shop, tmp_path):
    fetch_models(pins)
    moved = pins.hf_home.rename(tmp_path / "Łucja models")
    fetch.point_to_base(moved)
    said = json.loads((moved / "entities" / "model" / "gliner_config.json").read_text("utf-8"))["model_name"]
    assert said == str(moved / "entities" / "base")


def test_a_full_disk_is_seen_before_the_download(pins, shop, monkeypatch):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(fetch.shutil, "disk_usage", lambda _: usage(1, 1, 10**9))
    with pytest.raises(Fault) as found:
        fetch_models(pins)
    assert found.value.code == "disk_full" and shop.asked == []


def test_a_missing_ollama_is_named(tmp_path):
    with pytest.raises(Fault) as found:
        fetch_qwen(make_settings(tmp_path, ollama_host="http://127.0.0.1:9"))
    assert found.value.code == "ollama_off"


def test_the_lock_fits_the_pinned_revisions(settings):
    from app.core.config import read_yaml

    table = read_yaml(settings.config_dir / "models.yaml")
    rows = [
        *table["small_models"].values(),
        *table["layout_models"].values(),
        table["small_models"]["entities"]["base"],
    ]
    assert {(m["name"], m["revision"]) for m in fetch.lock()} == {(r["name"], r["revision"]) for r in rows}
    assert all(len(f["sha256"]) == 64 and f["size"] >= 0 for m in fetch.lock() for f in m["files"])


@pytest.mark.skipif(fetch.os.name != "nt", reason="Windows signatures")
def test_only_an_installer_of_ollama_is_trusted(tmp_path):
    fake = tmp_path / "OllamaSetup.exe"
    fake.write_bytes(b"MZ" + DATA)
    assert not fetch.signed_by_ollama(fake)
    other = fetch.Path(fetch.os.environ["SYSTEMROOT"]) / "System32" / "notepad.exe"
    assert not fetch.signed_by_ollama(other)
