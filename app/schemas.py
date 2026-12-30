from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.config import CENTER_LAT, CENTER_LON, RADIUS_KM, Provider


class Venue(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    price_coffee: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    price_beer: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    sitting_outside: bool
    stars: float = Field(ge=0, le=5, allow_inf_nan=False)
    category: Literal["cafe", "bar", "unknown"] = "unknown"
    address: str = ""
    source_url: str = ""
    distance_km: float = Field(default=0, ge=0)


class Area(BaseModel):
    name: str = "HFT Stuttgart"
    latitude: float = CENTER_LAT
    longitude: float = CENTER_LON
    radius_km: float = RADIUS_KM


class FilterResult(BaseModel):
    area: Area = Field(default_factory=Area)
    total_entries: int
    venues: list[Venue]
    excluded: list[Venue]
    data_notice: str


class RunEvent(BaseModel):
    agent: str
    action: str
    elapsed_ms: int


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Provider | None = None


class RunResult(FilterResult):
    run_id: str
    provider: Provider
    model: str
    summary: str
    agent_report: str
    events: list[RunEvent]
    duration_ms: int
    llm_used: bool
