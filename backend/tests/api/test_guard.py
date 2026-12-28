"""Other web pages must not reach the service, even while the token is a dummy."""

import pytest
from fastapi.testclient import TestClient

from app.api.guard import host_name
from app.main import create_app
from tests.conftest import make_profile


@pytest.fixture
def client(make_services):
    services = make_services(doubles=True)
    services.store.add([make_profile()])
    assert not services.settings.configured("api_token")
    with TestClient(create_app(services=services), base_url="http://127.0.0.1:8000") as c:
        yield c


@pytest.mark.parametrize("host", ["evil.example.com", "127.0.0.1.evil.example.com", "", "localhost@evil.example.com"])
def test_unknown_host_is_refused(client, host):
    answer = client.get("/health", headers={"Host": host})
    assert answer.status_code == 421 and answer.json()["code"] == "unknown_host"


@pytest.mark.parametrize("host", ["127.0.0.1:8000", "localhost:8000", "[::1]:8000", "LOCALHOST"])
def test_loopback_names_are_accepted(client, host):
    assert client.get("/health", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize(
    "origin", ["https://evil.example.com", "null", "http://localhost:3001", "http://127.0.0.1:8000"]
)
def test_post_from_an_unlisted_origin_is_refused(client, origin):
    answer = client.post("/runs", json={"company_id": "co1", "offline": True}, headers={"Origin": origin})
    assert answer.status_code == 403 and answer.json()["code"] == "unknown_origin"
    assert client.get("/health", headers={"Origin": origin}).status_code == 200


def test_post_from_a_listed_origin_or_without_one_is_accepted(client):
    body = {"company_id": "co1", "offline": True}
    assert client.post("/runs", json=body, headers={"Origin": "http://localhost:3000"}).status_code == 202
    assert client.post("/runs", json=body).status_code == 202


def test_host_names_are_read_without_the_port():
    assert (host_name("a.example:80"), host_name("a/b"), host_name("a:x")) == ("a.example", "", "")
