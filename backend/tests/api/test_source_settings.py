"""Keys and limits of the outside sources; every key here is made up."""

import logging

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.acquisition.m07_fetch.connectors import epo_ops
from app.core.limits import limit_of
from app.core.settings import Settings
from app.main import create_app
from tests.conftest import make_settings
from tests.web import connect

KEY, PASS = "synthetic-key-4711", "synthetic-pass-0815"  # gitleaks:allow


@pytest.fixture
def client(make_services):
    epo_ops._token.clear()
    epo_ops._next.clear()
    services = make_services(doubles=False)
    with TestClient(create_app(services=services), base_url="http://127.0.0.1", raise_server_exceptions=False) as c:
        c.services = services
        yield c


def source(client, name):
    return next(s for s in client.get("/settings/sources").json()["sources"] if s["source"] == name)


def post(client, name, **body):
    return client.post(f"/settings/sources/{name}", json=body)


def saved(client):
    settings = client.services.settings
    return Settings(_env_file=settings.key_file)


def test_a_key_is_saved_used_at_once_and_never_shown(client):
    assert source(client, "openalex")["status"] == "not set"
    answer = post(client, "openalex", values={"openalex_api_key": KEY})
    assert answer.status_code == 200 and answer.json()["status"] == "set"
    assert client.services.fetcher.configured("openalex")
    assert saved(client).openalex_api_key.get_secret_value() == KEY
    seen = answer.text + client.get("/settings/sources").text + client.get("/health").text
    assert KEY not in seen and KEY[:6] not in seen and KEY[-4:] not in seen
    assert post(client, "openalex", action="remove").json()["status"] == "not set"
    assert (
        not client.services.fetcher.configured("openalex") and KEY not in client.services.settings.key_file.read_text()
    )


def test_every_field_is_needed_and_nothing_foreign_is_taken(client):
    assert post(client, "epo_ops", values={"epo_ops_key": KEY}).status_code == 422
    assert post(client, "openalex", values={"api_token": KEY}).status_code == 422
    assert post(client, "openalex").status_code == 422
    assert post(client, "openalex", action="remove", values={"openalex_api_key": KEY}).status_code == 422
    assert post(client, "nowhere", action="remove").status_code == 404
    assert post(client, "sec_edgar", values={"sec_contact_name": "A", "sec_contact_email": "no"}).status_code == 422
    for bad in (f"{KEY}\nAPI_HOST=0.0.0.0", f"{KEY} x", f"{KEY}é"):
        answer = post(client, "openalex", values={"openalex_api_key": bad})
        assert answer.status_code == 422 and KEY not in answer.text
    assert not client.services.settings.key_file.exists()


def test_waiting_ends_with_the_key(client):
    waits = post(client, "epo_ops", action="wait").json()
    assert waits["status"] == "waiting" and waits["waiting_since"]
    assert saved(client).sources_waiting == "epo_ops"
    done = post(client, "epo_ops", values={"epo_ops_key": KEY, "epo_ops_secret": PASS}).json()
    assert done["status"] == "set" and done["waiting_since"] is None and saved(client).sources_waiting == ""


def test_a_paid_plan_raises_the_limit_and_the_limit_holds(client):
    limit = source(client, "openalex")["limit"]
    assert limit == {"amount": 1.0, "free": 1.0, "unit": "USD", "period": "day"}
    assert post(client, "openalex", limit=0.5).status_code == 422
    assert post(client, "comtrade", limit=5).status_code == 422
    assert post(client, "openalex", limit=5).json()["limit"]["amount"] == 5
    assert post(client, "epo_ops", limit=20).json()["limit"]["amount"] == 20
    services = client.services
    assert limit_of("epo_ops", services.config, services.settings) == 20e9
    assert saved(client).openalex_daily_usd == 5
    post(client, "openalex", values={"openalex_api_key": KEY})
    sent = connect(services, lambda _: httpx.Response(200, json={}, headers={"x-ratelimit-cost-usd": "2.4"}))
    results = [client.post("/settings/sources/openalex/test").json()["last_test"]["result"] for _ in range(4)]
    assert results == ["works", "works", "works", "busy"] and len(sent) == 3
    assert post(client, "openalex", limit=None).json()["limit"]["amount"] == 1.0


@pytest.mark.parametrize(
    ("answer", "result"), [(200, "works"), (401, "refused"), (403, "refused"), (404, "unreachable")]
)
def test_the_test_says_plainly_what_happened(client, answer, result):
    post(client, "comtrade", values={"comtrade_api_key": KEY})
    sent = connect(client.services, lambda r: httpx.Response(answer, text=r.headers["ocp-apim-subscription-key"]))
    found = client.post("/settings/sources/comtrade/test")
    assert found.json()["last_test"]["result"] == result and KEY not in found.text
    assert len(sent) == 1 and sent[0].headers["ocp-apim-subscription-key"] == KEY
    assert KEY not in str(client.services.store.traces(None))
    post(client, "comtrade", values={"comtrade_api_key": PASS})
    assert source(client, "comtrade")["last_test"] is None


def test_without_a_key_or_a_connection(client):
    assert client.post("/settings/sources/comtrade/test").json()["last_test"]["result"] == "not_set"
    post(client, "comtrade", values={"comtrade_api_key": KEY})

    def down(_):
        raise httpx.ConnectError("no internet")

    connect(client.services, down)
    assert client.post("/settings/sources/comtrade/test").json()["last_test"]["result"] == "unreachable"


def test_a_new_epo_secret_signs_in_again(client):
    def answer(request):
        if request.url.path.endswith("accesstoken"):
            good = httpx.BasicAuth(KEY, PASS)._auth_header == request.headers["authorization"]
            return httpx.Response(200 if good else 401, json={"access_token": "t", "expires_in": "1199"})
        return httpx.Response(200, text="<x/>")

    sent = connect(client.services, answer)
    test = "/settings/sources/epo_ops/test"
    post(client, "epo_ops", values={"epo_ops_key": KEY, "epo_ops_secret": PASS})
    assert client.post(test).json()["last_test"]["result"] == "works"
    post(client, "epo_ops", values={"epo_ops_key": KEY, "epo_ops_secret": "wrong"})
    assert client.post(test).json()["last_test"]["result"] == "refused"
    assert len(sent) == 3


def test_a_name_with_accents_is_sent_in_plain_letters(client):
    post(client, "sec_edgar", values={"sec_contact_name": "Synthétic Çelik", "sec_contact_email": "a@example.com"})
    sent = connect(client.services, lambda _: httpx.Response(200, json={}))
    assert client.post("/settings/sources/sec_edgar/test").json()["last_test"]["result"] == "works"
    assert sent[0].headers["user-agent"] == "Synthetic Celik a@example.com"


def test_a_key_saved_while_running_is_masked_in_the_log(client):
    from app.core.logging import _mask_secrets

    mask = _mask_secrets(client.services.settings)
    post(client, "openalex", values={"openalex_api_key": KEY})
    assert mask(logging, "info", {"event": f"x {KEY}"}) == {"event": "x ***"}


def test_an_installed_copy_needs_the_token_and_the_app_as_origin(make_services, tmp_path):
    with pytest.raises(RuntimeError):
        make_settings(tmp_path, app_env="installed").check_exposure()
    changes = {"app_env": "installed", "api_token": SecretStr(PASS), "allowed_origins": "http://tauri.localhost"}
    services = make_services(doubles=True, settings=changes)
    head = {"Authorization": f"Bearer {PASS}"}
    with TestClient(create_app(services=services), base_url="http://127.0.0.1") as c:
        assert c.get("/health").status_code == 401
        assert c.get("/health", headers=head | {"Authorization": "Bearer wrong"}).status_code == 401
        assert c.get("/health", headers=head | {"Origin": "http://tauri.localhost"}).status_code == 200
        for origin in ("http://localhost:3000", "https://evil.example.com", "null"):
            assert c.get("/health", headers=head | {"Origin": origin}).status_code == 403
        assert c.get("/openapi.json").status_code == 404 and c.get("/docs").status_code == 404
