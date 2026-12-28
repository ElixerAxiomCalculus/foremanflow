from datetime import UTC, datetime

import pytest
from pydantic import BaseModel, ValidationError
from pydantic_core import PydanticUndefined

from app.contracts import RECORD_TYPES, Observation, Provenance, Record
from app.contracts.records import CodeMatch
from app.core.errors import AppError

SAMPLES = {
    "str": "text",
    "int": 3,
    "float": 0.5,
    "bool": True,
    "Decimal": "12.50",
    "datetime": datetime(2026, 1, 2, tzinfo=UTC),
    "date": "2026-01-02",
}


def sample(kind: type[BaseModel]) -> BaseModel:
    """Fill the required fields of any record."""
    values = {}
    for name, field in kind.model_fields.items():
        if field.default is not PydanticUndefined or field.default_factory:
            continue
        note = field.annotation
        origin = getattr(note, "__origin__", None)
        if origin is list:
            values[name] = []
        elif origin is dict:
            values[name] = {}
        elif hasattr(note, "__args__"):
            first = note.__args__[0]
            values[name] = SAMPLES.get(getattr(first, "__name__", ""), first)
        elif isinstance(note, type) and issubclass(note, BaseModel):
            values[name] = sample(note)
        elif note.__name__ == "SourceTier":
            values[name] = 1
        else:
            values[name] = SAMPLES[note.__name__]
    return kind(**values)


@pytest.mark.parametrize("name", sorted(RECORD_TYPES))
def test_every_record_survives_saving_and_loading(name, services):
    record = sample(RECORD_TYPES[name]).model_copy(update={"company_id": "co1", "run_id": "run1"})
    services.store.add([record])
    assert services.store.get(record.id) == record


def test_unknown_field_is_refused():
    with pytest.raises(ValidationError):
        Record(surprise=1)
    with pytest.raises(ValidationError):
        CodeMatch(system="XYZ", code="1", description="", score=1)


def test_money_keeps_its_printed_digits(services):
    source = Provenance(tier=2, source_ref="synthetic", method="manual", confidence=1)
    row = Observation(
        firm_id="S1",
        fiscal_year="FY2025",
        variable="net_sales",
        value="512.40",
        unit="INR crore",
        provenance=source,
    )
    services.store.add([row])
    assert str(services.store.get(row.id).value) == "512.40"


def test_error_details_are_kept():
    assert AppError("x", a=1).details == {"a": 1}
