from __future__ import annotations

from collections.abc import Iterable
from importlib import import_module
from pathlib import Path
from typing import Any

from app.contracts import RECORD_TYPES
from app.core.agent import BaseAgent
from app.core.config import read_yaml
from app.core.prompting import QWEN_AGENTS

MODULE_PACKAGES = {
    "M01": "app.control.m01_orchestrator",
    "M02": "app.control.m02_gateway",
    "M03": "app.intake.m03_company_intake",
    "M04": "app.intake.m04_scoping",
    "M05": "app.intake.m05_peer_discovery",
    "M06": "app.acquisition.m06_retrieval_planning",
    "M07": "app.acquisition.m07_fetch",
    "M08": "app.acquisition.m08_documents",
    "M09": "app.repository.m09_evidence_store",
    "M10": "app.repository.m10_entity_graph",
    "M11": "app.repository.m11_data_quality",
    "M12": "app.domain.m12_finance",
    "M13": "app.domain.m13_company",
    "M14": "app.domain.m14_technology",
    "M15": "app.domain.m15_market_news",
    "M16": "app.analysis.m16_frontier",
    "M17": "app.analysis.m17_benchmark",
    "M18": "app.analysis.m18_technology",
    "M19": "app.analysis.m19_market_position",
    "M20": "app.analysis.m20_potential",
    "M21": "app.assurance.m21_interpretation",
    "M22": "app.assurance.m22_critic",
    "M23": "app.delivery.m23_visualisation",
    "M24": "app.delivery.m24_report",
    "M25": "app.operations.m25_observability",
    "M26": "app.operations.m26_industry_packs",
}


class Registry:
    """Agents checked one by one against architecture.yaml."""

    def __init__(self, architecture: Path) -> None:
        self.design: dict[str, dict[str, Any]] = {}
        self.modules: dict[str, dict[str, Any]] = {}
        self.agents: dict[str, BaseAgent] = {}
        raw = read_yaml(architecture)
        self.counts = raw["counts"]
        for subsystem in raw["subsystems"]:
            for module in subsystem["modules"]:
                self.modules[module["id"]] = {"name": module["name"], "subsystem": subsystem["id"]}
                for agent in module["agents"]:
                    self.design[agent["id"]] = {**agent, "module": module["id"]}

    def register(self, agent: BaseAgent) -> None:
        m = agent.manifest
        design = self.design.get(m.id)
        if design is None:
            raise ValueError(f"{m.id} is not in architecture.yaml")
        if (m.name, m.kind) != (design["name"], design["kind"]):
            raise ValueError(f"{m.id} is {m.name}/{m.kind}, design says {design['name']}/{design['kind']}")
        if list(agent.sub_agents) != design["sub_agents"]:
            raise ValueError(f"{m.id} sub-agents differ from the design: {list(agent.sub_agents)}")
        if (m.model_route == "qwen") != (m.id in QWEN_AGENTS):
            raise ValueError(f"{m.id} has the wrong Qwen route")
        unknown = {*m.reads, *m.writes} - set(RECORD_TYPES)
        if unknown:
            raise ValueError(f"{m.id} names unknown records {sorted(unknown)}")
        self.agents[m.id] = agent

    def load(self, modules: Iterable[str] = tuple(MODULE_PACKAGES)) -> Registry:
        for module in modules:
            for agent in getattr(import_module(MODULE_PACKAGES[module]), "AGENTS", []):
                self.register(agent())
        return self

    def get(self, agent_id: str) -> BaseAgent:
        return self.agents[agent_id]

    def missing(self) -> list[str]:
        return [a for a in self.design if a not in self.agents]

    def describe(self) -> list[dict[str, Any]]:
        return [
            {
                "id": agent_id,
                "name": d["name"],
                "module": d["module"],
                "kind": d["kind"],
                "method": d["method"],
                "build_step": d["build_step"],
                "status": "built" if agent_id in self.agents else "not_built",
                "sub_agents": d["sub_agents"],
            }
            for agent_id, d in self.design.items()
        ]
