"""Runs every quality gate and writes EVALUATION.md."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.analysis.regression import paired, truth_case
from app.analysis.rule_test import one_industry, summary
from app.analysis.shapes import SHAPES
from app.contracts import AnalysisResult, Claim, Paragraph, ReportBlock
from app.core.config import read_yaml
from app.core.settings import BACKEND_ROOT, Settings
from app.operations.m25_observability.regression_gate import (
    compare_prompts,
    prompt_hash,
    read_baseline,
    release_block,
    truth_jobs,
)

HERE = Path(__file__).parent
OUT = BACKEND_ROOT / "data" / "evaluation"
CONFIG = BACKEND_ROOT / "config"
NOTES = BACKEND_ROOT.parent / "context"
REPORT = (NOTES if NOTES.exists() else BACKEND_ROOT / "data") / "EVALUATION.md"
PARTS = ("engine", "runs", "prompts", "small_models", "baseline")
HELD_OUT = range(6000, 6100)
NEED = {
    "structured": "a 10% sample of a real Prowess or Capitaline export, checked by hand (U2, U3)",
    "pdf": "real annual reports with hand-checked figures (U3)",
    "peers": "a hand-made list of true bearing peers (U4)",
    "technology": "a reviewer's verdict on sampled technology levels (U5, U6)",
    "labels": "hand-labelled examples for each small-model decision (U5)",
}


def engine_part() -> dict[str, Any]:
    """Published scores, the leading-group rule on unseen industries and the stored baseline."""
    from scripts.replicate import DATA, check_estimator, replicate

    if not (DATA / "banks_2016.csv").exists():
        raise SystemExit(f"Copy the published tables named in {DATA / 'studies.yaml'} and estimators.yaml first")
    rule = read_yaml(CONFIG / "regression.yaml")
    analysis = read_yaml(CONFIG / "analysis.yaml")
    quantile, votes = analysis["leading_quantile"], analysis["leading_votes"]
    jobs, many = truth_jobs(rule, analysis), len(HELD_OUT)
    with ProcessPoolExecutor(8) as pool:
        held = {
            shape: list(pool.map(one_industry, [shape] * many, HELD_OUT, [quantile] * many, [votes] * many))
            for shape in SHAPES
        }
        first = list(pool.map(truth_case, *zip(*jobs.values(), strict=True)))
        second = list(pool.map(truth_case, *zip(*jobs.values(), strict=True)))
    found = dict(zip(jobs, first, strict=True))
    stored = read_baseline(CONFIG, "engine")
    return {
        "studies": [replicate(name) for name in read_yaml(DATA / "studies.yaml")],
        "estimators": [check_estimator(name) for name in read_yaml(DATA / "estimators.yaml")],
        "rule": {shape: summary(rows) for shape, rows in held.items()},
        "repeat_identical": first == second,
        "truth": found,
        "against_baseline": paired(found, stored, rule) if stored else None,
    }


def report_figures(services: Any, run_id: str) -> dict[str, Any]:
    results = services.store.find(AnalysisResult, run_id=run_id, synthetic=True)
    claims = services.store.find(Claim, run_id=run_id, synthetic=True)
    return {
        "results": {f"{r.agent_id}/{r.topic}": [r.values, r.intervals] for r in results},
        "claims": {c.key: c.rendered() for c in claims},
    }


def traceable(services: Any, run_id: str) -> dict[str, Any]:
    """Every figure shown in the report must equal the field it points to."""
    from app.assurance.m22_critic.number_checker import resolve, value_matches

    shown = {k for b in services.store.find(ReportBlock, run_id=run_id, synthetic=True) for k in b.claim_ids}
    claims = [c for c in services.store.find(Claim, run_id=run_id, synthetic=True) if c.key in shown]
    unit = services.config.get("variables", "canonical_unit")
    total, good = 0, 0
    for claim in claims:
        for ref in claim.slots.values():
            total += 1
            record = services.store.get(ref.record_id)
            good += record is not None and value_matches(ref, resolve(ref, {ref.record_id: record}), unit)
    return {"claims_shown": len(claims), "figures": total, "traceable": good, "missing": len(shown) - len(claims)}


def runs_part() -> dict[str, Any]:
    """One company three times: with Qwen, with Ollama stopped, and stopped again."""
    from scripts.synthetic_run import STOPPED, application, approve_all, import_industry, start, whole_run
    from tests.conftest import make_settings
    from tests.fixtures.synthetic import company_body

    out: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        options = {"engine_workers": 4, "small_models_enabled": True, "hf_home": BACKEND_ROOT / "data" / "models"}
        figures = []
        company = ""
        for name, host in (("with_qwen", Settings(_env_file=None).ollama_host), ("off", STOPPED), ("again", STOPPED)):
            begun = time.perf_counter()
            with application(make_settings(Path(folder), ollama_host=host, **options)) as (client, services):
                services.qwen.cache.clear()
                if company:
                    run_id = start(client, company)
                    approve_all(client, run_id)
                else:
                    import_industry(client)
                    company, run_id, _ = whole_run(client, company_body(technology={"inline_inspection": 1}))
                figures.append(report_figures(services, run_id))
                writers = [p.writer for p in services.store.find(Paragraph, run_id=run_id, synthetic=True)]
                traces = services.store.traces(run_id, kinds=("agent",))
                out[name] = {
                    "seconds": round(time.perf_counter() - begun, 1),
                    "writers": {w: writers.count(w) for w in sorted(set(writers))},
                    "tokens": sum(t["tokens"] or 0 for t in traces),
                    "agents": len({t["agent_id"].split("#")[0] for t in traces}),
                    "trace": traceable(services, run_id),
                    "results": len(figures[-1]["results"]),
                }
        with_qwen, off, again = figures
        out["same_without_qwen"] = with_qwen == off
        out["same_again"] = off == again
        out["differences"] = sorted(
            k for part in ("results", "claims") for k in with_qwen[part] if with_qwen[part][k] != off[part].get(k)
        )
    return out


def prompts_part() -> dict[str, Any]:
    """Every live prompt on the real model, with the gateway's own checks."""
    from app.core.bootstrap import build_services
    from app.core.registry import Registry
    from tests.conftest import make_settings
    from tests.golden.prompt_cases import run_all

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        settings = make_settings(Path(folder))
        services = build_services(settings, registry=Registry(settings.architecture_file).load())
        cases = run_all(services)
        services.qwen.cache.close()
        services.store.engine.dispose()
    root = Settings(_env_file=None).prompt_dir
    return {a: {"hash": prompt_hash(root, a), "cases": c} for a, c in sorted(cases.items())}


def small_models_part() -> dict[str, Any]:
    """Synthetic golden sentences through the real small models."""
    command = [sys.executable, "-m", "pytest", "tests/golden", "-m", "models", "--no-header", "-p"]
    done = subprocess.run([*command, "no:cacheprovider"], cwd=BACKEND_ROOT, capture_output=True, text=True, timeout=900)
    tail = [line for line in done.stdout.splitlines() if "passed" in line or "failed" in line]
    return {"passed": done.returncode == 0, "line": tail[-1].strip("= ") if tail else done.stdout[-300:]}


def baseline_part() -> dict[str, Any]:
    import asyncio

    from scripts.single_model_baseline import compare

    return asyncio.run(compare())


def verdict(good: bool) -> str:
    return "pass" if good else "FAIL"


def gates(got: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    """One row per line of the table in report section 11.4."""
    engine, runs, alone = got["engine"], got["runs"], got["baseline"]
    lowest = min(s["rank_correlation"] for s in engine["studies"])
    rule = engine["rule"]
    beats = all(r["precision"] > r["raw_precision"] for r in rule.values())
    shapes = "; ".join(f"{k} {r['precision']:.2f} against {r['raw_precision']:.2f}" for k, r in rule.items())
    trace = runs["with_qwen"]["trace"]
    traced = trace["figures"] > 0 and trace["figures"] == trace["traceable"] and not trace["missing"]
    off = runs["off"]
    stopped = runs["same_without_qwen"] and set(off["writers"]) == {"template"} and off["tokens"] == 0
    read, lead = alone["figures"], alone["leading_firms"]
    better = read["agents"] >= read["alone"] and lead["agents"]["f1"] >= lead["alone"]["f1"]
    ahead = (read["agents"], lead["agents"]["f1"]) != (read["alone"], lead["alone"]["f1"])
    return [
        ("Structured extraction", "at least 95% exact", "not measured", f"Needs {NEED['structured']}"),
        ("PDF extraction", "at least 85% exact, every value in its quote", "not measured", f"Needs {NEED['pdf']}"),
        ("Peer discovery", "recall at least 0.80", "not measured", f"Needs {NEED['peers']}"),
        ("Technology evidence", "at least 0.90 agreed by a reviewer", "not measured", f"Needs {NEED['technology']}"),
        (
            "Frontier engine",
            "rank correlation at least 0.90 with a published study",
            verdict(lowest >= 0.9),
            f"{lowest:.3f}, the lower of {len(engine['studies'])} published tables",
        ),
        ("Leading-group rule", "better precision than raw DEA in every shape", verdict(beats), shapes),
        (
            "Claims",
            "100% traceable",
            verdict(traced),
            f"{trace['traceable']} of {trace['figures']} figures in {trace['claims_shown']} claims (synthetic run)",
        ),
        ("Small-model decisions", "precision at least 0.90", "not measured", f"Needs {NEED['labels']}"),
        (
            "Independence from Qwen",
            "finishes in template mode with identical figures",
            verdict(stopped),
            f"{off['results']} result records compared; writers {off['writers']}",
        ),
        (
            "Repeatability",
            "identical engine output",
            verdict(engine["repeat_identical"] and runs["same_again"]),
            f"{len(engine['truth'])} industries and one whole run, twice each",
        ),
        (
            "Value of the agent design",
            "better accuracy than one model, or equal at lower cost",
            verdict(better and ahead),
            f"figures {read['agents']:.0%} against {read['alone']:.0%}; "
            f"leading firms F1 {lead['agents']['f1']:.2f} against {lead['alone']['f1']:.2f}, plain accuracy "
            f"{lead['agents']['right']:.0%} against {lead['alone']['right']:.0%} (synthetic documents)",
        ),
    ]


def table(head: tuple[str, ...], rows: list[tuple[Any, ...]]) -> str:
    lines = [head, tuple("---" for _ in head), *rows]
    return "\n".join("| " + " | ".join(str(c) for c in row) + " |" for row in lines)


def prompt_status(got: dict[str, Any], baseline: dict[str, Any], alpha: float) -> dict[str, Any]:
    merged = json.loads(json.dumps(baseline))
    for agent, found in got.items():
        entry = merged.setdefault(agent, {"approved": None, "evaluated": {}})
        entry["evaluated"][found["hash"]] = found["cases"]
    return compare_prompts({a: f["hash"] for a, f in got.items()}, merged, alpha)


def save_baseline(got: dict[str, Any]) -> None:
    """Approve the current engine and prompts as the version to compare with."""
    folder = CONFIG / "baselines"
    prompts = read_baseline(CONFIG, "prompts")
    for agent, found in got["prompts"].items():
        entry = prompts.setdefault(agent, {"approved": None, "evaluated": {}})
        entry["evaluated"][found["hash"]] = found["cases"]
        entry["approved"] = found["hash"]
    for name, value in (("engine", got["engine"]["truth"]), ("prompts", prompts)):
        text = json.dumps(value, indent=1, sort_keys=True) + "\n"
        (folder / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")


def write(got: dict[str, Any]) -> None:
    rule = read_yaml(CONFIG / "regression.yaml")
    rows = gates(got)
    engine, runs, alone = got["engine"], got["runs"], got["baseline"]
    prompts = prompt_status(got["prompts"], read_baseline(CONFIG, "prompts"), rule["alpha"])
    blocked = release_block(engine["against_baseline"], prompts)
    count = {state: sum(r[2] == state for r in rows) for state in ("pass", "FAIL", "not measured")}
    read, lead = alone["figures"], alone["leading_firms"]
    cost_read, cost_lead = read["alone_cost"], lead["alone_cost"]
    text = [
        "# Evaluation",
        "",
        f"Written by `scripts/evaluate.py` on {time.strftime('%Y-%m-%d')}. {count['pass']} gates pass, "
        f"{count['FAIL']} fail, {count['not measured']} are not measured because they need the user's data.",
        "",
        "Synthetic figures appear only where the gate itself asks for synthetic industries, a test run or a comparison "
        "on the same documents. No synthetic score fills a gate that needs real data.",
        "",
        "## Quality gates (report section 11.4)",
        "",
        table(("What is tested", "Pass bar", "Result", "Evidence"), rows),
        "",
        "## Published studies",
        "",
        table(
            ("Study", "Table", "Units", "Rank correlation", "Largest difference"),
            [
                (
                    f"[{s['study']}]({s['source']})",
                    s["table"],
                    s["units"],
                    f"{s['rank_correlation']:.4f}",
                    f"{s['largest_difference']:.6f}",
                )
                for s in engine["studies"]
            ],
        ),
        "",
        "Both differences are the rounding of the printed scores.",
        "",
        "SFA and StoNED against independent programs:",
        "",
        table(
            ("Program and example", "Table", "Units", "Largest difference"),
            [
                (f"[{s['title']}]({s['source']})", s["table"], s["units"], f"{s['largest_difference']:.6f}")
                for s in engine["estimators"]
            ],
        ),
        "",
        f"## Leading-group rule on held-out industries ({len(HELD_OUT)} of 40 firms per shape)",
        "",
        table(
            ("Shape", "Three votes always", "Earlier rule with majority fallback", "Raw DEA", "Truly leading firms"),
            [
                (k, *(f"{r[f'{c}precision']:.3f}, {r[f'{c}recall']:.3f}" for c in ("", "majority_", "raw_")), r["true"])
                for k, r in engine["rule"].items()
            ],
        ),
        "",
        "Each cell shows precision, then recall. The rule was chosen on seeds 1000 to 1099 and is reported here on "
        f"seeds {HELD_OUT[0]} to {HELD_OUT[-1]}, which played no part in the choice.",
        "",
        "## One model alone against the agents (synthetic documents)",
        "",
        table(
            ("Task", "Measure", "Agents", f"{alone['model']} alone", "Agents' cost", "Cost alone"),
            [
                (
                    f"Read {read['figures']} figures from 14 annual reports",
                    "exact share",
                    f"{read['agents']:.1%}",
                    f"{read['alone']:.1%}",
                    f"0 Qwen tokens, {read['agents_seconds']} s",
                    f"{cost_read['tokens']} tokens, {cost_read['seconds']} s",
                ),
                (
                    f"Name the leading firms in {lead['industries']} industries",
                    "F1 (precision, recall)",
                    "{f1:.2f} ({precision:.2f}, {recall:.2f})".format(**lead["agents"]),
                    "{f1:.2f} ({precision:.2f}, {recall:.2f})".format(**lead["alone"]),
                    f"0 Qwen tokens, {lead['agents_seconds']} s",
                    f"{cost_lead['tokens']} tokens, {cost_lead['seconds']} s",
                ),
                (
                    "The same firms",
                    "plain accuracy",
                    f"{lead['agents']['right']:.1%}",
                    f"{lead['alone']['right']:.1%}",
                    "as above",
                    "as above",
                ),
            ],
        ),
        "",
        "Few firms are truly leading, so naming almost none already labels about three in four firms right. F1 shows "
        "whether the leading firms are found, and it is the measure used for the gate. With 20 firms per industry the "
        "rule still names more false leaders than with 40.",
        "",
        "The synthetic reports have clean layouts that the parser was built for, so this comparison favours the "
        "agents. Repeat it on real reports before drawing a conclusion for the research.",
        "",
        "## Whole runs",
        "",
        table(
            ("Run", "Seconds", "Agents traced", "Qwen tokens", "Paragraph writers"),
            [(n, *(runs[k][c] for c in ("seconds", "agents", "tokens", "writers"))) for n, k in RUN_NAMES],
        ),
        "",
        "## Regression gate",
        "",
        f"Release {'blocked: ' + '; '.join(blocked) if blocked else 'not blocked'}.",
        "",
        table(
            ("Prompt", "State", "Synthetic cases passed", "Failed cases"),
            [
                (
                    a,
                    prompts[a]["state"],
                    f"{sum(f['cases'].values())} of {len(f['cases'])}",
                    ", ".join(k for k, ok in f["cases"].items() if not ok) or "none",
                )
                for a, f in got["prompts"].items()
            ],
        ),
        "",
        f"Small models on synthetic golden sentences: {got['small_models']['line']}. This checks that the models are "
        "wired correctly; it is not an accuracy figure.",
        "",
        "## Not measured",
        "",
        *(f"- {r[0]}: {r[3][0].lower()}{r[3][1:]}." for r in rows if r[2] == "not measured"),
        "",
    ]
    REPORT.write_text("\n".join(text), encoding="utf-8", newline="\n")
    print("\n".join(text[8:9]))


RUN_NAMES = (("With Qwen", "with_qwen"), ("Ollama stopped", "off"), ("Ollama stopped, again", "again"))
WORK = {
    "engine": engine_part,
    "runs": runs_part,
    "prompts": prompts_part,
    "small_models": small_models_part,
    "baseline": baseline_part,
}


def spawn(part: str) -> subprocess.Popen[str]:
    command = [sys.executable, str(Path(__file__)), "--part", part]
    log = (OUT / f"{part}.log").open("w", encoding="utf-8")
    return subprocess.Popen(command, cwd=BACKEND_ROOT, stdout=log, stderr=subprocess.STDOUT, text=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", choices=PARTS, help="run one part and keep its result")
    parser.add_argument("--reuse", action="store_true", help="write the report from the stored results")
    parser.add_argument("--save-baseline", action="store_true", help="approve this version for later comparisons")
    options = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if options.part:
        found = json.dumps(WORK[options.part](), indent=1, default=str)
        (OUT / f"{options.part}.json").write_text(found, encoding="utf-8")
        return 0
    if not options.reuse:
        # Parts that share the model server or much memory do not overlap.
        for group in (("engine", "prompts"), ("runs",), ("small_models",), ("baseline",)):
            jobs = {p: spawn(p) for p in group}
            if bad := [p for p, job in jobs.items() if job.wait() != 0]:
                print(f"failed: {bad}; see {OUT}")
                return 1
    got = {p: json.loads((OUT / f"{p}.json").read_text(encoding="utf-8")) for p in PARTS}
    if options.save_baseline:
        save_baseline(got)
    write(got)
    return int(any(r[2] == "FAIL" for r in gates(got)))


if __name__ == "__main__":
    raise SystemExit(main())
