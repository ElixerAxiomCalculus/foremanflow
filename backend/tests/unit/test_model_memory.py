import threading

import pytest

from app.acquisition.m08_documents import layout_parser
from app.contracts import RawDocument, RunState
from app.core.errors import Unavailable
from app.core.runner import Job, Runner
from app.nlp import hub as hub_file
from app.nlp.hub import ModelHub

SIZE = {"embeddings": 2.4, "reranker": 2.4, "entailment": 0.9}


@pytest.fixture
def crowded(settings, monkeypatch):
    """A hub on a pretend computer with 6 GB for models and other programs."""
    pins = {
        "memory": {"reserve_gb": 2.5, "keep_s": 0.0, "retry_s": 60.0},
        "small_models": {task: {"size_gb": size} for task, size in SIZE.items()},
    }
    hub = ModelHub(settings.model_copy(update={"small_models_enabled": True}), pins)
    hub._build = lambda task: object()
    hub.total = 6.0
    monkeypatch.setattr(hub_file, "free_memory", lambda: hub.total - sum(SIZE[t] for t in hub._loaded))
    return hub


def test_the_longest_idle_model_leaves_before_memory_runs_out(crowded):
    for task in ("embeddings", "entailment", "reranker"):
        crowded._load(task)
        assert hub_file.free_memory() >= 2.5
    assert crowded.state() == {"embeddings": "on demand", "reranker": "loaded", "entailment": "loaded"}


def test_nothing_leaves_while_there_is_room(crowded):
    crowded.total = 16.0
    for task in SIZE:
        crowded._load(task)
    crowded.trim()
    assert set(crowded.state().values()) == {"loaded"}


def test_a_model_in_recent_use_stays(crowded):
    crowded.memory["keep_s"] = 60.0
    crowded._load("embeddings")
    crowded._load("reranker")
    assert crowded.state()["embeddings"] == "loaded"


def test_a_model_in_recent_use_leaves_when_nothing_else_helps(crowded):
    crowded.memory |= {"keep_s": 60.0, "least_gb": 1.0}
    crowded.total = 5.0
    crowded._load("embeddings")
    crowded._load("reranker")
    assert crowded.state()["embeddings"] == "on demand" and crowded.state()["reranker"] == "loaded"


def test_a_load_that_fails_beside_others_is_repeated_alone(crowded):
    crowded.total = 16.0
    crowded._load("embeddings")

    def build(task):
        if crowded._loaded:
            raise OSError("The paging file is too small for this operation to complete. (os error 1455)")
        return object()

    crowded._build = build
    crowded._load("reranker")
    assert crowded.state()["reranker"] == "loaded" and crowded.state()["embeddings"] == "on demand"


def test_free_memory_counts_the_paging_file_limit(monkeypatch):
    from types import SimpleNamespace

    real = hub_file.free_memory()
    assert 0 < real < 4096
    monkeypatch.setattr(hub_file.psutil, "virtual_memory", lambda: SimpleNamespace(available=2**50))
    limited = hub_file.free_memory()
    assert limited < 2**20 or hub_file.sys.platform != "win32"


def test_trim_does_not_wait_for_a_working_model(crowded):
    crowded._load("embeddings")
    crowded.total = 3.0
    entered, over = threading.Event(), threading.Event()

    def work(model):
        entered.set()
        over.wait(10)

    worker = threading.Thread(target=crowded._use, args=("embeddings", work))
    worker.start()
    assert entered.wait(10)
    crowded.trim()
    assert crowded.state()["embeddings"] == "loaded"
    over.set()
    worker.join()
    crowded.trim()
    assert crowded.state()["embeddings"] == "on demand"


def test_a_failed_load_is_tried_again_later(crowded):
    crowded._build = lambda task: (_ for _ in ()).throw(MemoryError("no room"))
    with pytest.raises(Unavailable):
        crowded._load("reranker")
    crowded._build = lambda task: object()
    with pytest.raises(Unavailable):
        crowded._load("reranker")
    assert crowded.state()["reranker"] == "failed"
    crowded.memory["retry_s"] = 0.0
    crowded._load("reranker")
    assert crowded.state()["reranker"] == "loaded"


async def test_the_runner_trims_after_every_agent(services, monkeypatch):
    calls = []
    monkeypatch.setattr(services.models, "trim", lambda: calls.append(1))
    await Runner(services).execute(Job("M07.4"), RunState(run_id="r1", company_id="co1", synthetic=True))
    assert calls == [1]


async def test_layout_models_are_released_after_reading(services, monkeypatch):
    from app.contracts import SourceTier, utc_now
    from app.repository.vault import save_raw

    calls = []
    monkeypatch.setattr(layout_parser, "release", lambda: calls.append(1))
    monkeypatch.setattr(
        layout_parser, "parse", lambda *a: {"pages": [], "tables": [], "parser": "docling", "checks": []}
    )
    services.settings.small_models_enabled = True
    (services.settings.resolve(services.settings.hf_home) / "docling").mkdir(parents=True, exist_ok=True)
    sha = save_raw(services.settings, b"synthetic text")
    services.store.add(
        [
            RawDocument(
                origin="upload:x",
                fetched_at=utc_now(),
                sha256=sha,
                size=14,
                mime="text/plain",
                doc_type="news",
                tier=SourceTier.OPEN_WEB,
                licence="test",
                synthetic=True,
            )
        ]
    )
    state = RunState(run_id="r1", company_id="co1", synthetic=True)
    for _ in range(2):
        await Runner(services).execute(Job("M08.2"), state)
    assert calls == [1]


def test_no_model_load_may_use_the_network(settings, monkeypatch):
    import sentence_transformers
    import transformers

    seen = []

    class Fake:
        def __init__(self, name, **options):
            seen.append(options["local_files_only"])

        @classmethod
        def from_pretrained(cls, name, **options):
            return cls(name, **options)

        def eval(self):
            return self

    for module, names in (
        (sentence_transformers, ("SentenceTransformer", "CrossEncoder")),
        (transformers, ("AutoTokenizer", "AutoModelForSequenceClassification")),
    ):
        for name in names:
            monkeypatch.setattr(module, name, Fake)
    tasks = ("embeddings", "reranker", "entailment")
    pins = {"small_models": {t: {"name": "synthetic/model", "revision": "abc"} for t in tasks}}
    hub = ModelHub(settings.model_copy(update={"small_models_enabled": True}), pins)
    for task in tasks:
        hub._load(task)
    assert seen == [True] * 4


def test_idle_connections_outlive_a_model_load(settings, monkeypatch):
    from app import main

    asked = {}
    monkeypatch.setattr(main.uvicorn, "run", lambda app, **options: asked.update(options))
    main.serve(object(), settings)
    assert asked["timeout_keep_alive"] >= 60 and asked["host"] == "127.0.0.1"


def test_every_use_restores_the_thread_count(crowded):
    import psutil
    import torch

    torch.set_num_threads(2)
    assert crowded._use("embeddings", lambda _: torch.get_num_threads()) == psutil.cpu_count(logical=False)


def test_a_long_document_is_embedded_in_groups(crowded):
    import numpy as np

    sizes = []

    class Model:
        def encode(self, texts, **options):
            sizes.append(len(texts))
            return np.array([[float(t)] for t in texts])

    crowded._build = lambda task: Model()
    crowded.total = 16.0
    found = crowded.embed([str(n) for n in range(150)])
    assert sizes == [64, 64, 22] and found[:, 0].tolist() == list(range(150))


def test_all_model_work_has_one_thread(crowded):
    seen = set()

    def build(task):
        seen.add(threading.get_ident())
        return object()

    crowded._build = build
    crowded.total = 5.0

    def call(task):
        crowded._use(task, lambda _: seen.add(threading.get_ident()))

    for task in (*SIZE, *SIZE):
        caller = threading.Thread(target=call, args=(task,))
        caller.start()
        caller.join()
    assert len(seen) == 1 and threading.get_ident() not in seen


def test_all_layout_work_has_one_thread(monkeypatch, tmp_path):
    from app.nlp import docling_reader

    seen = set()
    monkeypatch.setattr(docling_reader, "_read", lambda *a: (seen.add(threading.get_ident()), ([], {}))[1])
    monkeypatch.setattr(docling_reader, "_drop", lambda: seen.add(threading.get_ident()))
    for _ in range(3):
        caller = threading.Thread(target=docling_reader.read_layout, args=(b"", [1], tmp_path))
        caller.start()
        caller.join()
    docling_reader.release()
    assert len(seen) == 1 and threading.get_ident() not in seen
