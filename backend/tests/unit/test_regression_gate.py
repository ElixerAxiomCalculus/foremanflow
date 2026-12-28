import json
import shutil

from app.analysis.regression import paired, paired_cases
from app.contracts import ControlNote, RunState
from app.core.runner import Job, Runner
from app.operations.m25_observability.regression_gate import compare_prompts, release_block

RULE = {"metrics": {"precision": "higher", "error": "lower"}, "alpha": 0.05}


def cases(precision, error, n=12):
    return {f"case-{i}": {"precision": precision + i / 100, "error": error + i / 100} for i in range(n)}


def test_paired_test_sees_a_loss_but_not_a_gain():
    old = cases(0.6, 0.2)
    assert not any(m["worse"] for m in paired(old, old, RULE)["metrics"].values())
    worse = paired(cases(0.5, 0.2), old, RULE)["metrics"]
    assert worse["precision"]["worse"] and not worse["error"]["worse"]
    assert paired(cases(0.6, 0.3), old, RULE)["metrics"]["error"]["worse"]
    assert not any(m["worse"] for m in paired(cases(0.7, 0.1), old, RULE)["metrics"].values())


def test_prompt_versions_are_compared_case_by_case():
    good, bad = dict.fromkeys(map(str, range(8)), True), dict.fromkeys(map(str, range(8)), False)
    assert paired_cases(bad, good, 0.05)["worse"] and not paired_cases(good, bad, 0.05)["worse"]
    stored = {"M03.1": {"approved": "a", "evaluated": {"a": good, "b": bad, "c": good}}}
    states = {d: compare_prompts({"M03.1": d}, stored, 0.05)["M03.1"]["state"] for d in "abcd"}
    assert states == {"a": "approved", "b": "worse", "c": "not worse", "d": "not evaluated"}


def test_release_is_blocked_with_a_reason():
    fine = paired(cases(0.6, 0.2), cases(0.6, 0.2), RULE)
    assert release_block(fine, {}) == []
    assert release_block(None, {}) == ["no stored engine baseline"]
    assert release_block(paired({}, cases(0.6, 0.2), RULE), {}) == [
        "the engine baseline shares no case with this version"
    ]
    worse = paired(cases(0.4, 0.2), cases(0.6, 0.2), RULE)
    assert "precision" in release_block(worse, {"M03.1": {"state": "not evaluated"}})[0]


async def gate(services, step=13):
    state = RunState(id="r1", run_id="r1", company_id="co1", synthetic=True, offline=True)
    services.store.save_run(state)
    done = await Runner(services).execute(Job("M25.3", step), state)
    assert done["status"] == "ok"
    return services.store.find(ControlNote, run_id="r1", synthetic=True)[-1].values


async def test_gate_passes_this_version(services):
    values = await gate(services)
    assert not values["blocked"], values["reasons"]
    assert values["engine"]["cases"] == 16


async def test_gate_blocks_without_or_against_the_baseline(services, tmp_path):
    config = tmp_path / "config"
    shutil.copytree(services.config.root, config)
    services.config.root = config
    path = config / "baselines" / "engine.json"
    better = {k: v | {"precision": v["precision"] + 0.2} for k, v in json.loads(path.read_text("utf-8")).items()}
    path.write_text(json.dumps(better), encoding="utf-8")
    assert "engine precision is worse than the baseline" in (await gate(services))["reasons"]
    path.unlink()
    assert (await gate(services, 14))["reasons"] == ["no stored engine baseline"]
