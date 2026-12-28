"""Runs one invented company through the whole service and leaves the reports in data/demo."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.core.settings import BACKEND_ROOT, get_settings
from scripts.synthetic_run import STOPPED, application, import_industry, whole_run
from tests.fixtures.synthetic import company_body, plan_body


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan-only", action="store_true", help="a start-up that has only a plan")
    parser.add_argument("--no-qwen", action="store_true", help="template mode, without the language model")
    options = parser.parse_args()
    folder = BACKEND_ROOT / "data" / "demo" / time.strftime("%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    own = get_settings()
    settings = own.model_copy(
        update={
            "data_dir": folder / "store",
            "database_url": f"sqlite:///{(folder / 'store' / 'store.db').as_posix()}",
            "checkpoint_db": folder / "store" / "checkpoints.db",
            "vector_dir": folder / "store" / "index",
            "hf_home": own.resolve(own.hf_home),
            "ollama_host": STOPPED if options.no_qwen else own.ollama_host,
            "log_level": "ERROR",
        }
    )
    (folder / "store").mkdir()
    print("Invented data only: no real company is in this demo. It takes about one to three minutes.")
    begun = time.perf_counter()
    body = plan_body() if options.plan_only else company_body(technology={"inline_inspection": 1})
    with application(settings) as (client, _):
        print(f"Language model: {client.get('/health').json()['qwen']}")
        import_industry(client)
        _, run_id, gates = whole_run(client, body)
        print(f"Run {run_id} passed gates {', '.join(gates)} in {time.perf_counter() - begun:.0f} s.")
        for ending in ("json", "html", "pdf"):
            answer = client.get(f"/runs/{run_id}/report", params={"depth": "full", "format": ending})
            answer.raise_for_status()
            (folder / f"report.{ending}").write_bytes(answer.content)
        question = {"question": "Which cost gap is the largest?"}
        found = client.post(f"/runs/{run_id}/questions", json=question).json()
    (folder / "question.json").write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Question: {question['question']}")
    print("Answer: " + " ".join(s["text"] for s in found["sentences"][:3]))
    print(f"Reports: {folder}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
