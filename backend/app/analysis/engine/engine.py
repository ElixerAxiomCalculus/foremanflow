"""Single entry point: analyze(panel, ...)."""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from .bootstrap import simar_wilson
from .ddf import range_directional
from .dea import dea_input
from .sfa import sfa_halfnormal
from .stoned import stoned


def _label(idx) -> str:
    return " | ".join(map(str, idx)) if isinstance(idx, tuple) else str(idx)


def analyze(
    panel: pd.DataFrame,
    inputs: list[str],
    outputs: list[str],
    target: Optional[dict] = None,
    target_name: str = "TARGET",
    rts: str = "vrs",
    bootstrap_B: int = 500,
    sfa_output: Optional[str] = None,
    seed: int = 0,
) -> dict:
    """Score the panel, and a planned or outside firm against it when given."""
    X = panel[inputs].to_numpy(float)
    Y = panel[outputs].to_numpy(float)
    names = [_label(i) for i in panel.index]
    n = len(names)
    warnings: list[str] = []
    rule = max(len(inputs) * len(outputs), 3 * (len(inputs) + len(outputs)))
    if n < rule:
        warnings.append(
            f"Only {n} DMUs for {len(inputs)} inputs x {len(outputs)} outputs; "
            f"rule of thumb asks for >= {rule}. Expect many firms on the frontier."
        )

    has_negative = bool((X < 0).any() or (Y < 0).any())
    out: dict = {
        "n_dmus": n,
        "inputs": inputs,
        "outputs": outputs,
        "rts": rts,
        "warnings": warnings,
        "firms": {},
    }

    # --- DEA + bootstrap (radial, needs non-negative data)
    if not has_negative:
        bs = simar_wilson(X, Y, rts=rts, B=bootstrap_B, seed=seed)
        for j, nm in enumerate(names):
            r = dea_input(X[j], Y[j], X, Y, rts)
            out["firms"][nm] = {
                "dea_theta": r.theta,
                "dea_theta_bias_corrected": float(bs.theta_bc[j]),
                "dea_ci95": [float(bs.ci_low[j]), float(bs.ci_high[j])],
                "dea_efficient": r.efficient,
                "peers": r.peers(names),
                "input_targets": dict(zip(inputs, map(float, r.input_targets))),
                "output_targets": dict(zip(outputs, map(float, r.output_targets))),
            }
        out["bootstrap"] = {"B": bs.B, "bandwidth": bs.bandwidth}
    else:
        warnings.append("Negative values present: radial DEA and bootstrap skipped; RDM used.")

    # --- RDM (handles negatives)
    for j, nm in enumerate(names):
        d = range_directional(X[j], Y[j], X, Y)
        out["firms"].setdefault(nm, {})["rdm_efficiency"] = d.efficiency

    # --- SFA and StoNED on one output
    yname = sfa_output or outputs[0]
    y = panel[yname].to_numpy(float)
    if (X > 0).all() and (y > 0).all():
        sfa = sfa_halfnormal(X, y, names=inputs)
        if sfa.wrong_skew:
            warnings.append("SFA: OLS residuals have wrong skew; inefficiency not identified.")
        out["sfa"] = {
            "output": yname,
            "converged": sfa.converged,
            "coefficients": dict(zip(sfa.terms, map(float, sfa.beta))),
            "sigma_u": sfa.sigma_u,
            "sigma_v": sfa.sigma_v,
        }
        for j, nm in enumerate(names):
            out["firms"][nm]["sfa_efficiency"] = float(sfa.efficiency[j])
    st = stoned(X, y, model="multiplicative" if (y > 0).all() else "additive")
    out["stoned"] = {
        "output": yname,
        "sigma_u": st.sigma_u,
        "sigma_v": st.sigma_v,
        "wrong_skew": st.wrong_skew,
        "solver_status": st.solver_status,
    }
    if st.solver_status != "optimal":
        warnings.append("StoNED: CNLS solved only approximately; treat its scores with caution.")
    for j, nm in enumerate(names):
        out["firms"][nm]["stoned_efficiency"] = float(st.efficiency[j])

    # --- model agreement
    cols = ["dea_theta", "rdm_efficiency", "sfa_efficiency", "stoned_efficiency"]
    df = pd.DataFrame(out["firms"]).T
    present = [c for c in cols if c in df.columns]
    agree = {}
    for i, a in enumerate(present):
        for b in present[i + 1 :]:
            va, vb = df[a].astype(float), df[b].astype(float)
            if va.nunique() > 1 and vb.nunique() > 1:
                agree[f"{a} vs {b}"] = float(spearmanr(va, vb)[0])
    out["model_rank_agreement_spearman"] = agree

    # --- scenario mode
    if target is not None:
        x0 = np.array([target[v] for v in inputs], float)
        y0 = np.array([target[v] for v in outputs], float)
        sc: dict = {"name": target_name, "mode": "scenario (target excluded from reference set)"}
        if not has_negative and (x0 >= 0).all() and (y0 >= 0).all():
            r = dea_input(x0, y0, X, Y, rts)
            sc["dea_status"] = r.status
            if r.status == "optimal":
                sc["dea_theta"] = r.theta
                sc["super_efficient_flag"] = r.theta > 1 + 1e-9
                sc["peers"] = r.peers(names)
                sc["input_targets"] = dict(zip(inputs, map(float, r.input_targets)))
                sc["input_gap_pct"] = {
                    v: float(100 * (t - x) / x) if x else None for v, t, x in zip(inputs, r.input_targets, x0)
                }
                sc["output_targets"] = dict(zip(outputs, map(float, r.output_targets)))
                sc["output_gap_pct"] = {
                    v: float(100 * (t - y_) / y_) if y_ else None for v, t, y_ in zip(outputs, r.output_targets, y0)
                }
                if sc["super_efficient_flag"]:
                    sc["note"] = (
                        f"Plan claims more than observed best practice: peers would need "
                        f"{r.theta:.2f}x the planned inputs to reach the planned output. "
                        "Treat the plan as over-optimistic until justified. Input targets "
                        "here are peer-implied requirements, not savings."
                    )
            elif r.status == "infeasible":
                sc["note"] = (
                    "VRS super-efficiency LP infeasible: the plan lies outside the "
                    "observed output range. Treat it as unsupported by peer data."
                )
        d = range_directional(x0, y0, X, Y)
        sc["rdm_efficiency"] = d.efficiency
        out["scenario"] = sc
    return out
