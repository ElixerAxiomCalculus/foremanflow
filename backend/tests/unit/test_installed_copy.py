"""Folders, workers, browser and files of a copy on another person's computer."""

import os
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

import pytest
from pydantic import SecretStr

from app.contracts import RunState
from app.control.m01_orchestrator.service import SET_ASIDE, RunService
from app.core import browser
from app.core.bootstrap import open_store
from app.core.errors import InvalidField, Unavailable
from app.core.keys import changed, clean, only_for_me, save, user_sid
from app.core.settings import BACKEND_ROOT, Settings, workers_for
from app.repository import vault
from app.repository.db import migrations
from app.repository.db.migrations import (
    DamagedDatabase,
    MigrationFailed,
    NewerDatabase,
    backups,
    daily,
    make_backup,
    restore,
    upgrade,
    version_of,
)
from app.repository.db.session import make_engine
from app.repository.db.store import Store
from app.version import RUN_FORMAT, VERSION


@pytest.mark.parametrize("name", ["Synthetic Person", "Łucja Çelik", "प्रिया"])
def test_every_folder_follows_the_data_folder(tmp_path, monkeypatch, name):
    root = tmp_path / name / "ForemanFlowData"
    monkeypatch.setenv("FOREMANFLOW_DATA_DIR", str(root))
    monkeypatch.delenv("HF_HOME")
    settings = Settings(_env_file=None)
    user = root / "user"
    assert settings.databases == [user / "store.db", user / "checkpoints.db"]
    assert settings.resolve(settings.vector_dir) == user / "index"
    assert settings.key_file == user / ".env" and settings.hf_home == root / "models"
    store = open_store(settings)
    store.save_run(RunState(id="r1", run_id="r1", company_id="co1", synthetic=True))
    assert store.run("r1") and (user / "store.db").exists()
    assert len(backups(settings.backup_dir)) == 0
    store.engine.dispose()
    open_store(settings).engine.dispose()
    assert len(backups(settings.backup_dir, "daily")) == 1


def test_a_development_copy_keeps_its_folders(monkeypatch):
    monkeypatch.delenv("FOREMANFLOW_DATA_DIR", raising=False)
    settings = Settings(_env_file=None)
    assert settings.data_path == BACKEND_ROOT / "data"
    assert settings.store_url == f"sqlite:///{(BACKEND_ROOT / 'data' / 'store.db').as_posix()}"
    assert settings.resolve(settings.key_file) == BACKEND_ROOT / ".env"
    assert settings.architecture_file.is_relative_to(BACKEND_ROOT)


@pytest.mark.parametrize(
    ("memory", "cores", "workers"), [(4, 2, 1), (8, 4, 3), (8, 8, 4), (16, 8, 4), (64, 32, 4), (16, 1, 1), (6, 8, 2)]
)
def test_workers_fit_the_computer(memory, cores, workers):
    assert workers_for(memory, cores) == workers


def test_edge_serves_when_chrome_is_missing(tmp_path, monkeypatch):
    for root in browser.ROOTS:
        monkeypatch.setenv(root, str(tmp_path / "none"))
    with pytest.raises(Unavailable):
        browser.installed_browser()
    for channel, place in reversed(browser.PLACES.items()):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        (tmp_path / place).parent.mkdir(parents=True)
        (tmp_path / place).touch()
        assert browser.installed_browser() == channel


def test_uploads_of_one_file_at_the_same_moment(settings):
    data, errors = b"synthetic" * 200_000, []
    ready = threading.Barrier(8)

    def upload():
        ready.wait()
        try:
            vault.save_raw(settings, data)
        except Exception as error:
            errors.append(error)

    for _ in range(5):
        threads = [threading.Thread(target=upload) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        name = vault.save_raw(settings, data)
        assert not errors and vault.read_raw(settings, name) == data
        kept = [p for p in settings.data_path.rglob("*") if p.is_file()]
        assert not [p for p in kept if p.suffix == ".part"]
        next(p for p in kept if p.name.startswith(name)).unlink()


def old_store(settings, *runs):
    store = Store(make_engine(settings.store_url))
    for run in runs:
        store.save_run(RunState(id=run, run_id=run, company_id="co1", synthetic=True))
    store.engine.dispose()
    return settings.databases


def add_column(db):
    db.execute("ALTER TABLE runs ADD COLUMN colour TEXT DEFAULT 'red'")


def columns(path):
    with closing(sqlite3.connect(path)) as db:
        return [row[1] for row in db.execute("PRAGMA table_info(runs)")]


def test_a_new_database_starts_at_the_newest_version(settings):
    store, *_ = old_store(settings)
    assert version_of(store) == migrations.latest(migrations.STEPS)


def test_a_database_from_before_the_versions_is_upgraded_with_a_backup(settings):
    store, *others = old_store(settings, "r1")
    with closing(sqlite3.connect(store)) as db:
        db.execute("PRAGMA user_version = 0")
    assert upgrade(store, others, settings.backup_dir, {2: add_column}) == 2
    assert version_of(store) == 2 and "colour" in columns(store)
    [backup] = backups(settings.backup_dir, "update")
    assert "colour" not in columns(backup / "store.db")
    assert upgrade(store, others, settings.backup_dir, {2: add_column}) == 2
    assert len(backups(settings.backup_dir)) == 1


def test_a_failed_step_leaves_the_database_as_it_was(settings):
    store, *others = old_store(settings, "r1")
    now = version_of(store)

    def broken(db):
        db.execute("DROP TABLE traces")
        raise RuntimeError("synthetic fault")

    with pytest.raises(MigrationFailed):
        upgrade(store, others, settings.backup_dir, {now + 1: add_column, now + 2: broken})
    assert version_of(store) == now and "colour" not in columns(store)
    again = Store(make_engine(settings.store_url))
    assert again.run("r1") and again.traces(None) == []
    again.engine.dispose()


def test_a_newer_database_is_left_alone(settings):
    store, _ = old_store(settings, "r1")
    with closing(sqlite3.connect(store)) as db:
        db.execute("PRAGMA user_version = 99")
    before = store.read_bytes()
    with pytest.raises(NewerDatabase):
        open_store(settings)
    assert store.read_bytes() == before and not settings.backup_dir.exists()


def test_only_three_backups_stay_and_a_damaged_file_makes_none(settings):
    files = old_store(settings, "r1")
    for _ in range(5):
        migrations.make_backup(files, settings.backup_dir)
    assert len(backups(settings.backup_dir, "update")) == 3
    assert daily(files, settings.backup_dir) and daily(files, settings.backup_dir) is None
    assert len(backups(settings.backup_dir)) == 4
    for saved in backups(settings.backup_dir, "daily"):
        migrations.remove(saved)
    files[0].write_bytes(b"not a database " * 1000)
    with pytest.raises(DamagedDatabase):
        daily(files, settings.backup_dir)
    with pytest.raises(DamagedDatabase):
        open_store(settings)
    restore(backups(settings.backup_dir)[0], files)
    store = open_store(settings)
    assert store.run("r1")
    store.engine.dispose()


def test_a_run_of_another_format_is_set_aside(make_services):
    services = make_services(doubles=True)
    old = RunState(id="r1", run_id="r1", company_id="co1", synthetic=True, status="waiting", run_format=RUN_FORMAT + 1)
    services.store.save_run(old)
    service = RunService(services)
    service.start()
    try:
        state = services.store.run("r1")
        assert state.status == "cancelled" and state.message == SET_ASIDE and state.company_id == "co1"
        new = service.create(RunState(company_id="co1", synthetic=True, offline=True))
        assert (new.app_version, new.run_format) == (VERSION, RUN_FORMAT)
        service.cancel(str(new.run_id))
    finally:
        service.stop()


def test_a_run_from_before_the_versions_counts_as_the_first_format():
    assert RunState(company_id="co1").run_format == 1


def test_key_file_keeps_its_other_lines(tmp_path):
    path = tmp_path / "Łucja Çelik" / ".env"
    path.parent.mkdir()
    path.write_text("# mine\nLOG_LEVEL=INFO\nOPENALEX_API_KEY=old\nOTHER='x y'\n", encoding="utf-8")
    save(path, {"openalex_api_key": "new'key\\#1", "comtrade_api_key": "abc"})
    text = path.read_text("utf-8")
    assert text.startswith("# mine\nLOG_LEVEL=INFO\n") and "OTHER='x y'\n" in text and "old" not in text
    settings = Settings(_env_file=path)
    assert settings.openalex_api_key.get_secret_value() == "new'key\\#1"
    assert settings.comtrade_api_key.get_secret_value() == "abc"
    save(path, {"openalex_api_key": None})
    assert "OPENALEX" not in path.read_text("utf-8")
    assert [p.name for p in path.parent.iterdir()] == [".env"]


def test_a_failed_save_leaves_the_old_file(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("OPENALEX_API_KEY=old\n", encoding="utf-8")
    monkeypatch.setattr(Path, "replace", lambda *_: (_ for _ in ()).throw(PermissionError("in use")))
    with pytest.raises(Unavailable):
        save(path, {"openalex_api_key": "new"})
    assert path.read_text("utf-8") == "OPENALEX_API_KEY=old\n" and len(list(tmp_path.iterdir())) == 1


@pytest.mark.skipif(os.name != "nt", reason="Windows rights")
def test_only_the_current_user_may_read_the_keys(tmp_path):
    import subprocess

    path = tmp_path / ".env"
    path.touch()
    # GitHub's machines give new files such entries of their own.
    for other in ("*S-1-5-18:F", "*S-1-5-32-544:F", "*S-1-1-0:R"):
        subprocess.run(["icacls", str(path), "/grant", other], capture_output=True, check=True)
    only_for_me(path)
    path.write_text("still mine", encoding="utf-8")
    rights = subprocess.run(["icacls", str(path), "/save", str(tmp_path / "acl")], capture_output=True, check=True)
    assert rights.returncode == 0
    saved = (tmp_path / "acl").read_text("utf-16-le")
    # Windows shortens the built-in administrator to LA.
    me = (user_sid(), "LA") if user_sid().endswith("-500") else (user_sid(),)
    assert saved.count("(A;") == 1 and any(f"(A;;FA;;;{name})" in saved for name in me)


@pytest.mark.parametrize("value", ["a\nB=1", "a\rb", "a\x00b", "a\u2028b", "${HOME}", "x" * 501])
def test_values_that_could_change_the_file_are_refused(value):
    with pytest.raises(InvalidField) as found:
        clean(value, "openalex_api_key")
    assert value not in found.value.message + str(found.value.details)


def test_the_key_file_never_enters_the_environment():
    """Shows names only, because the values would be real keys."""
    import crawl4ai

    assert crawl4ai.__name__ and os.environ["PYTHON_DOTENV_DISABLED"] == "1"
    names = [n.upper() for n, f in Settings.model_fields.items() if f.annotation is SecretStr]
    assert [n for n in names if n in os.environ] == []


def test_an_empty_file_gets_its_first_line():
    assert changed("", {"openalex_api_key": "k"}) == "OPENALEX_API_KEY='k'\n"


def test_the_way_back_touches_only_a_database_that_the_update_changed(settings, monkeypatch):
    from app import recover

    monkeypatch.setattr(recover, "get_settings", lambda: settings)
    store = settings.store_file
    store.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(store)) as db:
        db.executescript("CREATE TABLE notes (t TEXT); INSERT INTO notes VALUES ('old'); PRAGMA user_version = 1;")
    make_backup([store], settings.backup_dir)
    with closing(sqlite3.connect(store)) as db:
        db.executescript("INSERT INTO notes VALUES ('new');")
    assert recover.main("update") == 1
    with closing(sqlite3.connect(store)) as db:
        db.executescript("PRAGMA user_version = 2;")
    assert recover.main("update") == 0
    with closing(sqlite3.connect(store)) as db:
        assert db.execute("SELECT t FROM notes").fetchall() == [("old",)]
