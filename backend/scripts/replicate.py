"""Recompute figures that papers and independent programs print next to their data."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.analysis.engine import sfa_halfnormal, stoned
from app.analysis.engine.fast import scores
from app.core.config import read_yaml

DATA = Path(__file__).parents[1] / "tests" / "replication"


def replicate(name: str) -> dict[str, object]:
    study = read_yaml(DATA / "studies.yaml")[name]
    table = pd.read_csv(DATA / f"{name}.csv")
    inputs, outputs = table.filter(regex=r"^x\d").to_numpy(float), table.filter(regex=r"^y\d").to_numpy(float)
    ours = pd.Series(scores(inputs, outputs, study["returns"]))
    rounded = ours.round(study["decimals"])
    return {
        "study": study["title"],
        "source": study["source"],
        "table": study["table"],
        "units": len(table),
        "rank_correlation": float(table["published"].corr(rounded, method="spearman")),
        "largest_difference": float((ours - table["published"]).abs().max()),
        "bar": 0.90,
    }


def check_estimator(name: str) -> dict[str, object]:
    """SFA efficiencies or StoNED residuals against the printed ones."""
    study = read_yaml(DATA / "estimators.yaml")[name]
    table = pd.read_csv(DATA / f"{name}.csv")
    inputs, y = table.filter(regex=r"^x\d").to_numpy(float), table["y1"].to_numpy(float)
    if study["method"] == "sfa":
        ours = sfa_halfnormal(inputs, y).efficiency
    else:
        ours = np.log(y / stoned(inputs, y).fitted)
    difference = float(np.abs(ours - table["published"]).max())
    return {k: study[k] for k in ("title", "source", "table")} | {"units": len(table), "largest_difference": difference}


def main() -> None:
    found = [replicate(name) for name in read_yaml(DATA / "studies.yaml")]
    found += [check_estimator(name) for name in read_yaml(DATA / "estimators.yaml")]
    print(json.dumps(found, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
