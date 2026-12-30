from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.config import CENTER_LAT, CENTER_LON, MAX_RADIUS_KM, MIN_RADIUS_KM, RADIUS_KM, Provider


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


class SearchArea(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    latitude: float = Field(default=CENTER_LAT, ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(default=CENTER_LON, ge=-180, le=180, allow_inf_nan=False)
    radius_km: float = Field(
        default=RADIUS_KM, ge=MIN_RADIUS_KM, le=MAX_RADIUS_KM, allow_inf_nan=False
    )


class Area(SearchArea):
    name: Literal["HFT Stuttgart", "Custom center"] = "HFT Stuttgart"

    @classmethod
    def from_search(cls, area: SearchArea) -> "Area":
        at_hft = abs(area.latitude - CENTER_LAT) < 1e-7 and abs(area.longitude - CENTER_LON) < 1e-7
        return cls(
            latitude=area.latitude,
            longitude=area.longitude,
            radius_km=area.radius_km,
            name="HFT Stuttgart" if at_hft else "Custom center",
        )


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
    area: SearchArea = Field(default_factory=SearchArea)


class RunResult(FilterResult):
    run_id: str
    provider: Provider
    model: str
    summary: str
    agent_report: str
    events: list[RunEvent]
    duration_ms: int
    llm_used: bool
