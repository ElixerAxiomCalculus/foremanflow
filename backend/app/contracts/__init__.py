from app.contracts import records as _records
from app.contracts.agent import Agent, AgentManifest, Result, Task
from app.contracts.base import (
    Basis,
    FigureStatus,
    Kind,
    Problem,
    Provenance,
    Quantity,
    Record,
    SourceTier,
    Status,
    Strict,
    Usage,
    new_id,
    utc_now,
)
from app.contracts.records import *  # noqa: F403

RECORD_TYPES: dict[str, type[Record]] = {
    name: item
    for name, item in vars(_records).items()
    if isinstance(item, type) and issubclass(item, Record) and item is not Record
}

__all__ = [
    "RECORD_TYPES",
    "Agent",
    "AgentManifest",
    "Basis",
    "FigureStatus",
    "Kind",
    "Problem",
    "Provenance",
    "Quantity",
    "Record",
    "Result",
    "SourceTier",
    "Status",
    "Strict",
    "Task",
    "Usage",
    "new_id",
    "utc_now",
    *RECORD_TYPES,
]
