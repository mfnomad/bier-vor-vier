import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def client():
    return TestClient(create_app(Settings(_env_file=None, llm_provider="demo")))


def test_health_catalog_and_ui(client):
    assert client.get("/api/health").json() == {"status": "ok", "csv_entries": 10}
    assert len(client.get("/api/venues").json()["venues"]) == 10
    config = client.get("/api/config").json()
    assert config["area"] == {
        "name": "HFT Stuttgart",
        "latitude": 48.7803,
        "longitude": 9.1728,
        "radius_km": 10.0,
    }
    assert "api_key" not in str(config).lower()
    for path in ("/", "/static/app.js", "/static/styles.css", "/static/vendor/leaflet.js"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["X-Content-Type-Options"] == "nosniff"
    response = client.get("/api/data.csv")
    assert response.status_code == 200
    assert "venues.csv" in response.headers["content-disposition"]
    assert len(response.text.splitlines()) == 11


def test_demo_run_works_without_ollama_or_api_key(client):
    result = client.post("/api/runs", json={"provider": "demo"})
    assert result.status_code == 200
    assert result.json()["llm_used"] is False
    assert len(result.json()["venues"]) == 10
    assert result.headers["cache-control"] == "no-store"


def test_missing_key_and_invalid_inputs(client):
    assert client.post("/api/runs", json={"provider": "openai"}).status_code == 400
    assert client.post("/api/runs", json={"provider": "invalid"}).status_code == 422
    assert client.post("/api/runs", json={"radius_km": 9999}).status_code == 422
    assert client.post("/api/runs", json={"csv_path": "/etc/passwd"}).status_code == 422


def test_bad_dataset_returns_useful_error(tmp_path):
    app = create_app(Settings(_env_file=None, data_path=tmp_path / "missing.csv"))
    with TestClient(app) as client:
        response = client.get("/api/venues")
        assert response.status_code == 422
        assert "configured files" in response.json()["detail"]


async def test_provider_errors_are_sanitized(monkeypatch):
    async def broken(*args, **kwargs):
        raise RuntimeError("secret-key-and-request-details")

    monkeypatch.setattr("app.main.run_orchestration", broken)
    app = create_app(Settings(_env_file=None))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/api/runs", json={"provider": "ollama"})
    assert response.status_code == 502
    assert "secret" not in response.text


async def test_timeout_and_busy_run(monkeypatch):
    entered, release = asyncio.Event(), asyncio.Event()

    async def blocked(*args, **kwargs):
        entered.set()
        await release.wait()
        raise TimeoutError()

    monkeypatch.setattr("app.main.run_orchestration", blocked)
    app = create_app(Settings(_env_file=None))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        first = asyncio.create_task(client.post("/api/runs", json={"provider": "demo"}))
        await entered.wait()
        second = await client.post("/api/runs", json={"provider": "demo"})
        assert second.status_code == 429
        release.set()
        assert (await first).status_code == 504
        assert (await client.post("/api/runs", json={"provider": "demo"})).status_code == 504
