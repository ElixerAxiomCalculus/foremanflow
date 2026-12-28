"""Stores every figure of the synthetic run, or compares a new run with the stored figures."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.contracts import AnalysisResult, Claim
from app.core.settings import BACKEND_ROOT, get_settings
from scripts.synthetic_run import STOPPED, application, import_industry, whole_run
from tests.fixtures.synthetic import company_body

STORED = BACKEND_ROOT / "config" / "baselines"
# The SFA search ends on a flat top here, so another processor stops up to 0.008 away.
SEARCHED, SEARCH_MARGIN = "sfa", 0.02
RECORD_ID = re.compile(r"\b[0-9a-f]{32,64}\b")


def without_ids(value: Any) -> Any:
    """Record ids are new in every store, so they are not compared."""
    if isinstance(value, dict):
        return {RECORD_ID.sub("id", str(k)): without_ids(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [without_ids(v) for v in value]
    return RECORD_ID.sub("id", value) if isinstance(value, str) else value


def figures(models: bool) -> dict[str, Any]:
    own = get_settings()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        folder = Path(name)
        settings = own.model_copy(
            update={
                "data_dir": folder,
                "database_url": f"sqlite:///{(folder / 'store.db').as_posix()}",
                "checkpoint_db": folder / "checkpoints.db",
                "vector_dir": folder / "index",
                "hf_home": own.resolve(own.hf_home),
                "ollama_host": STOPPED,
                "small_models_enabled": models,
                "log_level": "ERROR",
            }
        )
        with application(settings) as (client, services):
            import_industry(client)
            _, run_id, _ = whole_run(client, company_body(technology={"inline_inspection": 1}))
            results = services.store.find(AnalysisResult, run_id=run_id, synthetic=True)
            claims = services.store.find(Claim, run_id=run_id, synthetic=True)
            blocks = client.get(f"/runs/{run_id}/report").json()["blocks"]
    found = {
        "results": {f"{r.agent_id}/{r.topic}": [r.values, r.intervals, r.warnings] for r in results},
        "claims": {c.key: c.rendered() for c in claims},
        "blocks": [[b["section"], b["block_type"], b["title"], b["content"].get("rows")] for b in blocks],
    }
    cleaned: dict[str, Any] = without_ids(json.loads(json.dumps(found, default=str)))
    return cleaned


def close(old: float, new: float, path: str) -> bool:
    margin = SEARCH_MARGIN if SEARCHED in path.split("/") else 1e-9
    return math.isclose(old, new, rel_tol=1e-6, abs_tol=margin)


def differences(old: Any, new: Any, path: str = "", near: bool = False) -> list[str]:
    if isinstance(old, dict) and isinstance(new, dict):
        keys = sorted(set(old) | set(new))
        return [d for k in keys for d in differences(old.get(k, "absent"), new.get(k, "absent"), f"{path}/{k}", near)]
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        return [
            d for i, (a, b) in enumerate(zip(old, new, strict=True)) for d in differences(a, b, f"{path}/{i}", near)
        ]
    if near and isinstance(old, float) and isinstance(new, float) and close(old, new, path):
        return []
    return [] if old == new else [f"{path}: {str(old)[:80]} became {str(new)[:80]}"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", action="store_true", help="use the small models")
    parser.add_argument("--store", action="store_true", help="replace the stored figures")
    parser.add_argument("--near", action="store_true", help="accept the small differences of another processor")
    options = parser.parse_args()
    path = STORED / f"synthetic_run_{'full' if options.models else 'basic'}.json"
    found = figures(options.models)
    if options.store:
        path.write_text(json.dumps(found, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        print(f"Stored {len(found['results'])} results and {len(found['claims'])} claims in {path.name}")
        return 0
    changed = differences(without_ids(json.loads(path.read_text(encoding="utf-8"))), found, near=options.near)
    more = [f"and {len(changed) - 30} more"] if len(changed) > 30 else []
    word = "The same within the margin" if options.near else "Identical"
    print("\n".join(changed[:30] + more) or f"{word}: {len(found['results'])} results, {len(found['claims'])} claims")
    return 1 if changed else 0


if __name__ == "__main__":
    raise SystemExit(main())
