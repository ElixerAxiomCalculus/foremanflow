from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.analysis.m16_frontier.noise_aware_engine import UNSETTLED
from app.analysis.panel import from_profile
from app.assurance.claim_maker import ClaimMaker, redo_reasons
from app.contracts import AnalysisResult, ControlNote, CoverageReport, PanelSnapshot, Peer, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context

Found = dict[str, AnalysisResult]
LEVEL = 1e-6


def certainty_of(low: float, high: float, edge: float) -> str:
    return "high" if high < edge or low > edge else "low"


def position_claims(make: ClaimMaker, found: Found) -> None:
    """Score, group, scale and plan range."""
    env, unc, scen, group = (found.get(t) for t in ("envelopment", "uncertainty", "scenarios", "leading_group"))
    main = env.values["main"] if env else None
    if env and main:
        row, base = env.values["company"][main], f"company/{main}"
        theta, bounds = row.get("theta"), unc.intervals.get("company") if unc else None
        slots: dict[str, Any] = {"theta": (env, f"{base}/theta")}
        if unc and bounds:
            slots = {
                "corrected": (unc, "company/corrected"),
                "low": (unc, "intervals/company/0"),
                "high": (unc, "intervals/company/1"),
            } | slots
        used: list[Record] = [env, unc] if unc and bounds else [env]
        tail = "_range" if unc and bounds else ""
        if theta is None and row.get("rdm") is not None and env.values["negative"]:
            make.add("position_range_model", {"rdm": (env, f"{base}/rdm")}, [env], "medium", 1.0)
        elif theta is None and scen and main in scen.values["scenarios"]:
            make.add("position_outside", {"sales": (scen, f"scenarios/{main}/sales")}, [scen, env], "high", 1.0)
        elif theta is not None and theta > 1 + LEVEL:
            make.add(f"position_above{tail}", slots, used, "medium", 1.0)
        elif theta is not None and theta >= 1 - LEVEL:
            make.add(f"position_level{tail}", slots, used, "medium", 1.0)
        elif theta is not None:
            sure = certainty_of(*bounds, 1.0) if bounds else "medium"
            make.add(f"position_behind{tail}", slots, used, sure, 1.0)
        size = row.get("size")
        if row.get("scale") is not None and row["scale"] < 0.98 and size in ("too_small", "too_large"):
            name = "scale_small" if size == "too_small" else "scale_large"
            make.add(name, {"scale": (env, f"{base}/scale")}, [env], "medium", 1 - row["scale"])
    if group and group.values["company"]["voter_count"] >= group.values["needed"]:
        own = group.values["company"]
        slots = {"votes": (group, "company/votes"), "voters": (group, "company/voter_count")}
        make.add(
            "group_in" if own["leading"] else "group_out", slots, [group], "low" if own["split"] else "medium", 0.5
        )
    if scen and scen.values["ranges"]["theta"] and len(scen.values["scenarios"]) > 1:
        slots = {"low": (scen, "ranges/theta/0"), "high": (scen, "ranges/theta/1")}
        make.add("plan_range", slots, [scen], "medium", 0.6)


def heavy_peer(found: Found, peers: dict[str, Peer]) -> str | None:
    """The firm-year that carries more than half of the peer mix."""
    env, unc = found.get("envelopment"), found.get("uncertainty")
    main = env.values["main"] if env else None
    mix = (env.values["company"][main].get("peers") or {}) if env and main else {}
    name = max(mix, key=lambda n: (mix[n], n), default=None)
    if name is None or unc is None or mix[name] <= 0.5 * sum(mix.values()):
        return None
    firm = name.rsplit(" ", 1)[0]
    without = unc.values.get("company", {}).get("without_each_firm", {})
    return name if firm in peers and without.get(firm) is not None else None


def dominant_claim(make: ClaimMaker, found: Found, peers: dict[str, Peer]) -> None:
    """Says beside the score that it rests on a single firm."""
    env, unc = found.get("envelopment"), found.get("uncertainty")
    name = heavy_peer(found, peers)
    if env and unc and name:
        firm = name.rsplit(" ", 1)[0]
        slots = {
            "firm": (peers[firm], "name"),
            "weight": (env, f"company/{env.values['main']}/peers/{name}"),
            "theta": (unc, f"company/without_each_firm/{firm}"),
        }
        make.add("dominant_peer", slots, [env, unc, peers[firm]], "high", 0.4)


def ratio_paths(name: str) -> dict[str, str]:
    return {"label": f"labels/{name}", "value": f"ratios/{name}/value", "median": f"ratios/{name}/median"}


def as_good(ratio: Mapping[str, Any]) -> bool:
    """On the peer median or on its better side."""
    return bool(ratio["value"] <= ratio["median"] if ratio["better"] == "low" else ratio["value"] >= ratio["median"])


def peer_claims(make: ClaimMaker, found: Found, peers: dict[str, Peer], most: int = 4) -> None:
    """Weights in the comparison mix and the leading firms."""
    env, group = found.get("envelopment"), found.get("leading_group")
    main = env.values["main"] if env else None
    if env and main:
        mix = env.values["company"][main].get("peers") or {}
        told = heavy_peer(found, peers)
        for name in sorted(mix, key=lambda n: (-mix[n], n))[:most]:
            if (peer := peers.get(name.rsplit(" ", 1)[0])) and name != told:
                slots = {"firm": (peer, "name"), "weight": (env, f"company/{main}/peers/{name}")}
                make.add("peer_weight", slots, [env, peer], "high", 0.1 * mix[name])
    if group and group.values.get("leading_names"):
        slots = {"voters": (group, "voter_count"), "firms": (group, "leading_names")}
        make.add("peer_leading", slots, [group], "medium", 0.2)


def main_claims(make: ClaimMaker, values: AnalysisResult) -> None:
    """The cost that stands out, apart from the reduction that applies to every input."""
    rows, general = values.values["gaps"], values.values.get("general_cut", 0.0)
    apart = [i for i, r in enumerate(rows) if r.get("stands_out")]
    costs = [i for i in apart if rows[i]["kind"] == "cost"]
    main = max(costs, key=lambda i: rows[i]["slack"], default=None)
    whole = {"general": (values, "general_cut")} if general > LEVEL else {}
    if main is not None:
        slots = {"label": (values, f"gaps/{main}/name"), "own": (values, f"gaps/{main}/cut")} | whole
        sure = "high" if rows[main]["interval"] and rows[main]["interval"][0] > 0 else "medium"
        make.add("main_difference" if whole else "main_difference_only", slots, [values], sure, 1.0)
    elif whole:
        make.add("main_difference_none", whole, [values], "medium", 1.0)
    for i in apart:
        if i != main:
            slots = {"own": (values, f"gaps/{i}/cut"), "label": (values, f"gaps/{i}/label")}
            make.add("also_different", slots, [values], "medium", 0.9)
    if main is not None and whole and any(r["raw"] > LEVEL and not r.get("stands_out") for r in rows):
        make.add("general_reduction", whole, [values], "medium", 0.9)


def gap_claims(
    make: ClaimMaker, found: Found, sales: float | None, most: int = 3, lines: Mapping[str, str] | None = None
) -> None:
    """Main difference, bridge, rupee values and ratios."""
    bridge, values, ranks = (found.get(t) for t in ("cost_bridge", "gap_values", "percentiles"))
    scale = sales or 1.0
    if bridge:
        gap = bridge.values["running_cost_gap"]
        make.add(
            "bridge_more" if gap > 0 else "bridge_less",
            {"gap": (bridge, "running_cost_gap")},
            [bridge],
            "medium",
            abs(gap),
        )
    if values:
        main_claims(make, values)
    rows = values.values["gaps"] if values else []
    ratio_of = {line: name for name, line in (lines or {}).items()}
    kinds = {"%": "percent", "days": "days", "times": "times"}
    beside: set[str] = set()
    # A line counts as a gap only when an observed mix of peers does better.
    costs = [i for i, r in enumerate(rows) if r["kind"] == "cost" and r["raw"] > LEVEL]
    largest = max(costs, key=lambda i: rows[i]["value"], default=None)
    if values and rows and largest is None:
        make.add("gap_none", {}, [values], "medium", 0.5)
    for i, row in enumerate(rows):
        if values is None or row["raw"] <= LEVEL:
            continue
        base = f"gaps/{i}"
        slots: dict[str, Any] = {"label": (values, f"{base}/label"), "value": (values, f"{base}/value")}
        kind, sure = "plain", "low"
        if row["interval"]:
            slots |= {"low": (values, f"{base}/interval/0"), "high": (values, f"{base}/interval/1")}
            slots |= {"raw": (values, f"{base}/raw")}
            kind, sure = ("sure", "high") if row["interval"][0] > 0 else ("unsure", "low")
        make.add(f"{'largest' if i == largest else 'value'}_{kind}", slots, [values], sure, row["value"] / scale)
        name = ratio_of.get(row.get("line"), "")
        ratio = ranks.values["ratios"].get(name) if ranks else None
        if ranks and ratio and as_good(ratio):
            beside.add(name)
            slots = {n: (ranks, p) for n, p in ratio_paths(name).items()}
            make.add(f"fine_{kinds[ranks.values['units'][name]]}", slots, [ranks], sure, 0.1 + row["value"] / scale)
    if ranks:
        # A difference of less than 3% is not worth a sentence.
        ratios = {
            k: r
            for k, r in ranks.values["ratios"].items()
            if k not in beside and r["better"] != "none" and abs(r["value"] - r["median"]) > 0.03 * abs(r["median"])
        }
        behind = {k: r["percentile"] - 50 if r["better"] == "low" else 50 - r["percentile"] for k, r in ratios.items()}
        order = sorted(behind, key=lambda k: (-behind[k], k))
        picked = [k for k in order if behind[k] >= 10][:most] + [k for k in reversed(order) if behind[k] <= -10][:1]
        for k in picked:
            side = "worse" if behind[k] > 0 else "better"
            slots = {n: (ranks, p) for n, p in ratio_paths(k).items()}
            make.add(f"ratio_{side}_{kinds[ranks.values['units'][k]]}", slots, [ranks], "medium", abs(behind[k]) / 1000)


def potential_claims(make: ClaimMaker, found: Found, sales: float | None, most: int = 5, risks: int = 3) -> None:
    """Ceiling, headroom, plan, levers and the largest risks."""
    scen, levers = found.get("scenarios"), found.get("levers")
    if scen:
        main = scen.values["main"]
        row = scen.values["scenarios"].get(main) if main else None
        if row and row["ceiling"] is not None and row["state"] == "within":
            slots = {"ceiling": (scen, f"scenarios/{main}/ceiling"), "sales": (scen, f"scenarios/{main}/sales")}
            make.add("ceiling_room", slots, [scen], "medium", row["room"] / max(row["sales"], 1e-9))
        for i, name in enumerate(scen.values["ranges"]["above_best_practice"]):
            row = scen.values["scenarios"][name]
            if name != "actual" and row["ceiling"] is not None:
                base = f"scenarios/{name}"
                slots = {
                    "scenario": (scen, f"ranges/above_best_practice/{i}"),
                    "sales": (scen, f"{base}/sales"),
                    "ceiling": (scen, f"{base}/ceiling"),
                }
                make.add("plan_above", slots, [scen], "high", 0.5)
    room, register = found.get("headroom"), found.get("risks")
    if room and room.values["room"] > 0:
        slots = {"limit": (room, "limit_label"), "value": (room, "value")}
        make.add("headroom", slots, [room], "medium", room.values["room"] / max(room.values["sales"], 1e-9))
    for i, row in enumerate(register.values["risks"][:risks] if register else []):
        if register is not None:
            make.add("risk", {"risk": (register, f"risks/{i}/text")}, [register], "medium", 0.01 * row["score"])
    for i, row in enumerate(levers.values["levers"] if levers else []):
        if levers is None or i >= most:
            break
        base = f"levers/{i}"
        lever: dict[str, Any] = {"lever": (levers, f"{base}/text")}
        if row["type"] == "cost":
            make.add(
                "lever_value",
                {"label": (levers, f"{base}/label"), "value": (levers, f"{base}/value")} | lever,
                [levers],
                row["certainty"],
                row["value"] / (sales or 1.0),
            )
        elif row["type"] == "scale":
            make.add("lever_scale", lever | {"loss": (levers, f"{base}/loss")}, [levers], "medium", row["loss"])
        else:
            lever |= {"own": (levers, f"{base}/levels/0"), "leader": (levers, f"{base}/levels/1")}
            make.add("lever_technology", lever, [levers], "medium", 0.1 * row["weight"])


def confidence_claims(make: ClaimMaker, found: Found, peers: dict[str, Peer], coverage: CoverageReport | None) -> None:
    """Every open point the engines recorded."""
    seen: set[str] = set()
    for topic in sorted(found):
        # These notes are stated by a claim of their own or by the scenario engine.
        if topic in ("maturity", "capability_gaps", "levers", "envelopment"):
            continue
        for i, text in enumerate(found[topic].warnings):
            if text not in seen and text != UNSETTLED and not text.startswith("The score moves"):
                seen.add(text)
                make.add("note", {"note": (found[topic], f"warnings/{i}")}, [found[topic]], "high", 0.02)
    unc, group = found.get("uncertainty"), found.get("leading_group")
    company = unc.values.get("company", {}) if unc else {}
    worst = company.get("most_influential")
    heavy = heavy_peer(found, peers)
    if heavy and heavy.rsplit(" ", 1)[0] == worst:
        # The score itself names this firm.
        worst = None
    if unc and worst in peers and abs(company["without_each_firm"][worst] - company["theta"]) > 0.02:
        slots = {"firm": (peers[worst], "name"), "theta": (unc, f"company/without_each_firm/{worst}")}
        make.add("influence", slots, [unc, peers[worst]], "medium", 0.03)
    if group and group.values["company"]["split"]:
        make.add("agreement", {}, [group], "high", 0.04)
    if coverage and coverage.firms_complete < coverage.firms_total:
        slots = {"complete": (coverage, "firms_complete"), "total": (coverage, "firms_total")}
        make.add("coverage", slots, [coverage], "high", 0.03)
    noise = found.get("noise_aware")
    if noise and UNSETTLED in noise.warnings:
        # It comes last, so every other statement keeps its number.
        make.add("note", {"note": (noise, f"warnings/{noise.warnings.index(UNSETTLED)}")}, [noise], "high", 0.02)


class FinanceInterpreter(BaseAgent):
    manifest = manifest(
        "M21.1",
        "Finance Interpreter",
        "worker",
        "AnalysisResult Peer CoverageReport PanelSnapshot CompanyFigures CompanyProfile ControlNote",
        "Claim",
    )
    sub_agents = {"Position claims": position_claims, "Peer claims": peer_claims, "Gap claims": gap_claims}

    async def run(self, task: Task, ctx: Context) -> Result:
        found = {r.topic: r for r in ctx.read(AnalysisResult)}
        if not found:
            return Result.missing("analysis results")
        snapshot = ctx.latest(PanelSnapshot)
        unit = snapshot.unit if snapshot else ctx.config.get("variables", "canonical_unit")
        peers = {p.firm_id: p for p in ctx.read(Peer) if p.decision == "include"}
        make = ClaimMaker(
            ctx.config.load("templates/claims"), 1, unit, task.loop, redo_reasons(ctx.read(ControlNote), task.loop)
        )
        scen, profile = found.get("scenarios"), ctx.profile()
        sales = scen.values["scenarios"][scen.values["main"]]["sales"] if scen and scen.values["main"] else None
        if sales is None and profile:
            sales = next((c.values.get("net_sales") for c in from_profile(profile, unit)), None)
        position_claims(make, found)
        dominant_claim(make, found, peers)
        peer_claims(make, found, peers)
        ratios = ctx.config.load("ratios")["ratios"]
        gap_claims(make, found, sales, lines={k: r["line"] for k, r in ratios.items() if r.get("line")})
        potential_claims(make, found, sales)
        confidence_claims(make, found, peers, ctx.latest(CoverageReport))
        return Result.of([*make.claims])
