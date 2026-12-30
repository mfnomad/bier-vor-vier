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
        assert "CSV file not found" in response.json()["detail"]
        assert str(tmp_path / "missing.csv") in response.json()["detail"]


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


def test_metadata_permission_error_is_visible_in_http_and_logs(tmp_path, monkeypatch, caplog):
    from pathlib import Path

    settings = Settings(_env_file=None, metadata_path=tmp_path / "venues.metadata.json")
    real_open = Path.open

    def open_with_denial(path, *args, **kwargs):
        if path == settings.metadata_path:
            raise PermissionError(13, "Permission denied", str(path))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_with_denial)
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/venues")
    assert response.status_code == 422
    assert "Permission denied reading metadata file" in response.json()["detail"]
    assert str(settings.metadata_path) in response.json()["detail"]
    assert "ro,Z" in response.json()["detail"]
    assert "Venue dataset load failed" in caplog.text


@pytest.mark.parametrize(
    "area,expected",
    [
        ({"radius_km": 0.5}, 1),
        ({"radius_km": 30}, 10),
        ({"latitude": 52.52, "longitude": 13.405, "radius_km": 30}, 0),
    ],
)
def test_preview_and_agent_run_use_same_selected_area(client, area, expected):
    preview_response = client.get("/api/venues", params=area)
    assert preview_response.status_code == 200
    preview = preview_response.json()
    run_response = client.post("/api/runs", json={"provider": "demo", "area": area})
    assert run_response.status_code == 200
    run = run_response.json()
    assert len(preview["venues"]) == expected
    assert run["venues"] == preview["venues"]
    assert run["excluded"] == preview["excluded"]
    assert run["area"] == preview["area"]
    assert run["total_entries"] == 10
    assert run["area"]["radius_km"] == area["radius_km"]
    assert f"{area['radius_km']:g} km" in run["summary"]


def test_changing_center_updates_distances_and_name(client):
    area = {"latitude": 48.77112, "longitude": 9.17926, "radius_km": 0.5}
    response = client.get("/api/venues", params=area)
    assert response.status_code == 200
    result = response.json()
    assert result["area"]["name"] == "Custom center"
    assert result["venues"][0]["name"] == "Kuchenliebe"
    assert result["venues"][0]["distance_km"] == 0
    assert all(v["distance_km"] <= 0.5 for v in result["venues"])
    assert all(v["distance_km"] > 0.5 for v in result["excluded"])


@pytest.mark.parametrize(
    "area",
    [
        {"radius_km": 30.001},
        {"radius_km": 0.49},
        {"radius_km": -1},
        {"radius_km": "nan"},
        {"latitude": 90.01},
        {"latitude": "inf"},
        {"longitude": 180.01},
        {"name": "client-supplied label"},
    ],
)
def test_area_validation_applies_to_preview_and_run(client, area):
    assert client.get("/api/venues", params=area).status_code == 422
    assert client.post("/api/runs", json={"provider": "demo", "area": area}).status_code == 422


def test_config_exposes_slider_limits(client):
    config = client.get("/api/config").json()
    assert config["area"]["name"] == "HFT Stuttgart"
    assert config["area"]["radius_km"] == 10
    assert config["radius_limits"] == {"min_km": 0.5, "max_km": 30, "step_km": 0.5}
