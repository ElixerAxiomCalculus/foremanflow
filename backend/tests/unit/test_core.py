import pytest
from pydantic import SecretStr
from sqlalchemy import text

from app.contracts import CompanyProfile, ControlNote, Fact, Firm, Peer, Result
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.errors import UndeclaredAccess
from app.core.logging import _mask_secrets
from app.core.registry import Registry
from tests.conftest import make_profile, make_settings


def test_registry_matches_the_design(settings):
    registry = Registry(settings.architecture_file).load()
    assert (len(registry.modules), len(registry.design)) == (26, 125)
    assert sum(len(d["sub_agents"]) for d in registry.design.values()) == 375


def test_registry_refuses_a_renamed_agent(settings):
    class Wrong(BaseAgent):
        manifest = manifest("M01.2", "Boss", "worker")
        sub_agents = {}

    with pytest.raises(ValueError, match="design says"):
        Registry(settings.architecture_file).register(Wrong())


def test_undeclared_read_and_write_are_blocked(services):
    ctx = Context(services, manifest("M09.9", "x", "worker", "Fact", "Fact"), "co1", "run1")
    assert ctx.read(Fact) == []
    with pytest.raises(UndeclaredAccess):
        ctx.read(Peer)
    with pytest.raises(UndeclaredAccess):
        ctx.adopt(ControlNote(agent_id="x", topic="y"))
    with pytest.raises(UndeclaredAccess):
        _ = ctx.models


def test_companies_cannot_see_each_other(services):
    services.store.add([make_profile("co1"), make_profile("co2", name="Other Synthetic Works")])
    ctx = Context(services, manifest("M09.9", "x", "worker", "CompanyProfile"), "co1", "run1")
    assert [p.company_id for p in ctx.read(CompanyProfile)] == ["co1"]


def test_tables_are_append_only(services):
    firm = Firm(firm_id="S1", name="Synthetic 1", synthetic=True)
    services.store.add([firm])
    with pytest.raises(Exception, match="append-only"), services.store.engine.begin() as connection:
        connection.execute(text("UPDATE shared_records SET payload='x'"))
    services.store.add([firm.revise(name="Synthetic One")])
    assert [f.name for f in services.store.find(Firm)] == ["Synthetic One"]
    assert len(services.store.find(Firm, history=True)) == 2


def test_real_token_is_needed_off_loopback(tmp_path):
    with pytest.raises(RuntimeError, match="API_TOKEN"):
        make_settings(tmp_path, api_host="0.0.0.0").check_exposure()
    make_settings(tmp_path, api_host="0.0.0.0", api_token=SecretStr("real-token")).check_exposure()


def test_secrets_are_hidden(tmp_path):
    settings = make_settings(tmp_path, epo_ops_key=SecretStr("k3y-value"))
    assert "k3y-value" not in repr(settings)
    assert _mask_secrets(settings)(None, "info", {"event": "got k3y-value"}) == {"event": "got ***"}
    assert "epo_ops_key" not in settings.dummy_keys()


def test_missing_input_result():
    result = Result.missing("panel")
    assert result.status == "partial" and result.problems[0].code == "missing_input"


def test_closed_model_hub_lets_go_of_its_models_and_can_load_again(settings):
    import weakref

    from app.nlp.hub import ModelHub

    class Model:
        pass

    hub = ModelHub(settings.model_copy(update={"small_models_enabled": True}), {"small_models": {"entities": {}}})
    hub._build = lambda task: Model()
    first = weakref.ref(hub._load("entities"))
    assert first() is not None and hub.state() == {"entities": "loaded"}
    hub.close()
    assert first() is None and hub.state() == {"entities": "on demand"}
    assert isinstance(hub._load("entities"), Model)
