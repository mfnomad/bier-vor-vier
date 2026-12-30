import asyncio
import logging
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.catalog import DATA_NOTICE, CatalogError, load_and_filter
from app.config import MAX_RADIUS_KM, MIN_RADIUS_KM, Settings
from app.models import ProviderConfigurationError
from app.orchestrator import AgentExecutionError, run_orchestration
from app.schemas import Area, FilterResult, RunRequest, RunResult, SearchArea

STATIC = Path(__file__).parent / "static"
logger = logging.getLogger("uvicorn.error")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    application = FastAPI(title="Stuttgart Venue Agents", version="1.0.0")
    application.state.settings = settings
    # One active run per process limits local CPU/memory usage and accidental API spend.
    run_lock = asyncio.Lock()

    @application.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https://tile.openstreetmap.org; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        if request.url.path == "/" or request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @application.exception_handler(CatalogError)
    async def catalog_error(request: Request, exc: CatalogError):
        from fastapi.responses import JSONResponse

        logger.warning("Venue dataset load failed: %s", exc)
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @application.get("/api/health")
    async def health():
        result = load_and_filter(settings)
        return {"status": "ok", "csv_entries": result.total_entries}

    @application.get("/api/config")
    async def config():
        return {
            "area": Area(),
            "radius_limits": {"min_km": MIN_RADIUS_KM, "max_km": MAX_RADIUS_KM, "step_km": 0.5},
            "default_provider": settings.llm_provider,
            "models": {p: settings.model_name(p) for p in ("ollama", "openai", "demo")},
            "data_notice": DATA_NOTICE,
            "run_timeout_seconds": settings.run_timeout_seconds,
        }

    @application.get("/api/status")
    async def status():
        ollama_ready = False
        ollama_message = "Ollama is unreachable. Start the local Compose profile."
        try:
            async with httpx.AsyncClient(timeout=3) as client:
                response = await client.get(settings.ollama_base_url.rstrip("/") + "/api/tags")
                response.raise_for_status()
                names = {m.get("name") for m in response.json().get("models", [])}
                ollama_ready = settings.ollama_model in names
                ollama_message = (
                    "Model ready"
                    if ollama_ready
                    else (f"Waiting for {settings.ollama_model}. Check the ollama-pull service.")
                )
        except (httpx.HTTPError, ValueError, AttributeError):
            pass
        key_set = bool(settings.openai_api_key.get_secret_value())
        return {
            "ollama": {"ready": ollama_ready, "message": ollama_message},
            "openai": {
                "ready": key_set,
                "message": (
                    "Server key configured; API access is checked when you run."
                    if key_set
                    else "Set OPENAI_API_KEY in .env and recreate the app container."
                ),
            },
            "demo": {"ready": True, "message": "Runs the Python filter without a model."},
        }

    @application.get("/api/venues", response_model=FilterResult)
    async def venues(area: Annotated[SearchArea, Query()]):
        # A clearly labeled CSV preview, independent of model availability.
        return load_and_filter(settings, area)

    @application.get("/api/data.csv")
    async def csv_download():
        # Validate before exposing a corrupted dataset.
        load_and_filter(settings)
        return FileResponse(settings.data_path, media_type="text/csv", filename="venues.csv")

    @application.post("/api/runs", response_model=RunResult)
    async def run(request: RunRequest):
        if run_lock.locked():
            raise HTTPException(429, "An agent run is already active. Try again when it finishes.")
        async with run_lock:
            try:
                return await run_orchestration(settings, request.provider, area=request.area)
            except ProviderConfigurationError as exc:
                raise HTTPException(400, str(exc)) from exc
            except CatalogError:
                raise
            except TimeoutError as exc:
                raise HTTPException(
                    504, "The model timed out. Check model readiness or retry."
                ) from exc
            except AgentExecutionError as exc:
                raise HTTPException(502, str(exc)) from exc
            except Exception as exc:
                # Provider exception text can contain request details; never return it.
                raise HTTPException(
                    502,
                    (
                        "The model run failed. Check the Ollama model/download or OpenAI key, "
                        "model access and quota. CSV preview and demo mode remain available."
                    ),
                ) from exc

    @application.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    application.mount("/static", StaticFiles(directory=STATIC), name="static")
    return application


app = create_app()
