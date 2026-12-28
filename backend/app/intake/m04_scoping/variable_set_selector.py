from __future__ import annotations

from typing import Any

import numpy as np

from app.analysis.panel_cells import cells_of
from app.contracts import Observation, Result, Task, VariableSet
from app.core.agent import BaseAgent, manifest
from app.core.context import Context

Cells = dict[tuple[str, str], dict[str, float]]


def allowed_menu(table: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Variables a panel may use, defaults first."""
    menu = table["menu"]
    inputs = [*table["default_inputs"], *(v for v in menu["inputs"] if v not in table["default_inputs"])]
    outputs = [*table["default_outputs"], *(v for v in menu["outputs"] if v not in table["default_outputs"])]
    return inputs, outputs


def published_share(cells: Cells, names: list[str]) -> dict[str, float]:
    """Share of firms that publish each variable in at least one year."""
    firms = {f for f, _ in cells}
    return {
        n: round(sum(any(n in v for (f, _), v in cells.items() if f == firm) for firm in firms) / max(1, len(firms)), 4)
        for n in names
    }


def sample_size_rule(firms: int, inputs: int, outputs: int) -> str | None:
    """Rule R7."""
    need = max(inputs * outputs, 3 * (inputs + outputs))
    return f"Only {firms} firms; rule R7 asks for at least {need}" if firms < need else None


def screen(cells: Cells, inputs: list[str], output: str) -> tuple[dict[str, float], list[tuple[str, str, float]]]:
    """Variance inflation and pair correlation of cost shares, so size does not hide the picture."""
    rows = [v for v in cells.values() if all(v.get(n, 0) > 0 for n in [*inputs, output])]
    if len(rows) < len(inputs) + 3 or len(inputs) < 2:
        return {}, []
    logs = np.log(np.array([[r[n] / r[output] for n in inputs] for r in rows]))
    if np.any(logs.std(axis=0) < 1e-12):
        return {}, []
    corr = np.corrcoef(logs.T)
    vif = np.diag(np.linalg.pinv(corr))
    pairs = [(inputs[i], inputs[j], float(corr[i, j])) for i in range(len(inputs)) for j in range(i + 1, len(inputs))]
    return {n: round(float(v), 3) for n, v in zip(inputs, vif, strict=True)}, pairs


class VariableSetSelector(BaseAgent):
    manifest = manifest("M04.4", "Variable Set Selector", "worker", "Observation", "VariableSet")
    sub_agents = {
        "Variable menu filter": allowed_menu,
        "Peers-publish-it test": published_share,
        "Sample-size rule R7": sample_size_rule,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        table, rules = ctx.config.load("variables"), ctx.config.load("scope/selection")
        menu_in, menu_out = allowed_menu(table)
        inputs, outputs = list(table["default_inputs"]), list(table["default_outputs"])
        shared = [o for o in ctx.read(Observation) if o.company_id is None]
        cells = cells_of(shared, table["canonical_unit"])
        firms = {f for f, _ in cells}
        dropped: dict[str, str] = {}
        warnings = []
        share = published_share(cells, [*menu_in, *menu_out])
        if len(firms) < rules["min_firms_to_judge"]:
            warnings.append(
                f"Figures of only {len(firms)} firms are stored, so the default variables are kept unchecked"
            )
        else:
            for name in list(inputs):
                if share[name] >= rules["min_availability"]:
                    continue
                dropped[name] = f"published by {share[name]:.0%} of the firms"
                inputs.remove(name)
                spare = rules["substitutes"].get(name)
                if spare and share.get(spare, 0) >= rules["min_availability"]:
                    inputs.append(spare)
            for a, b, r in screen(cells, inputs, outputs[0])[1]:
                if abs(r) > rules["max_correlation"] and a in inputs and b in inputs:
                    dropped[b] = f"moves with {a} (correlation {r:.2f})"
                    inputs.remove(b)
            while (vif := screen(cells, inputs, outputs[0])[0]) and max(vif.values()) > rules["max_vif"]:
                worst = max(vif, key=lambda n: vif[n])
                dropped[worst] = f"variance inflation {vif[worst]:.0f}"
                inputs.remove(worst)
        rule = sample_size_rule(len(firms), len(inputs), len(outputs)) if firms else None
        found = screen(cells, inputs, outputs[0])[0]
        return Result.of(
            [
                VariableSet(
                    inputs=inputs,
                    outputs=outputs,
                    dropped=dropped,
                    availability=share,
                    vif=found,
                    warnings=[*warnings, *([rule] if rule else [])],
                )
            ]
        )
