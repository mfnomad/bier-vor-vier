"""Strict CSV loading and deterministic geospatial filtering. No model does distance math."""

import csv
import json
from math import asin, cos, isfinite, radians, sin, sqrt
from pathlib import Path

from pydantic import ValidationError

from app.config import CENTER_LAT, CENTER_LON, RADIUS_KM, Settings
from app.schemas import Area, FilterResult, SearchArea, Venue

CSV_COLUMNS = [
    "name",
    "langtitude",
    "longtitude",
    "price_coffee",
    "price_beer",
    "sitting_outside",
    "stars",
]
DATA_NOTICE = (
    "Real venue names and sourced map locations; prices and outdoor seating are illustrative "
    "demo values, not verified offers. Ratings are lookup snapshots from 28 December 2026. "
    "Blank prices mean unknown, not free."
)
EARTH_RADIUS_KM = 6371.0088


class CatalogError(ValueError):
    """The configured dataset cannot be loaded safely."""


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance on the IUGG mean-radius sphere (not walking distance)."""
    phi1, phi2 = radians(lat1), radians(lat2)
    dphi, dlam = phi2 - phi1, radians(lon2 - lon1)
    a = sin(dphi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(dlam / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(sqrt(min(1.0, max(0.0, a))))


def parse_number(value: str) -> float:
    # Decimal comma is supported in quoted CSV fields, including "4,8 /5".
    number = float(value.strip().split("/")[0].strip().replace(",", "."))
    if not isfinite(number):
        raise ValueError("a finite number is required")
    return number


def parse_bool(value: str) -> bool:
    value = value.strip().lower()
    if value not in {"true", "false"}:
        raise ValueError("sitting_outside must be true or false")
    return value == "true"


def file_access_error(kind: str, path: Path, exc: OSError) -> CatalogError:
    if isinstance(exc, PermissionError):
        return CatalogError(
            f"Permission denied reading {kind} file '{path}'. "
            "The app runs as a nonroot user: check file/directory read permissions. "
            "On Fedora/SELinux, use './data:/app/data:ro,Z' and recreate the app container."
        )
    if isinstance(exc, FileNotFoundError):
        return CatalogError(
            f"{kind} file not found: '{path}'. "
            "Check that both venues.csv and venues.metadata.json exist in the mounted data folder."
        )
    return CatalogError(f"Cannot read {kind} file '{path}': {exc.strerror or type(exc).__name__}")


def load_metadata(metadata_path: Path) -> dict:
    try:
        content = metadata_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise file_access_error("metadata", metadata_path, exc) from exc
    except UnicodeError as exc:
        raise CatalogError(f"Metadata file '{metadata_path}' must be UTF-8 encoded") from exc
    try:
        metadata = json.loads(content)
    except json.JSONDecodeError as exc:
        raise CatalogError(
            f"Invalid JSON in metadata file '{metadata_path}' "
            f"at line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc
    if not isinstance(metadata, dict) or not isinstance(metadata.get("venues"), dict):
        raise CatalogError(f"Metadata file '{metadata_path}' must contain a 'venues' object")
    return metadata["venues"]


def load_venues(csv_path: Path, metadata_path: Path) -> list[Venue]:
    lookup = load_metadata(metadata_path)
    try:
        venues: list[Venue] = []
        names: set[str] = set()
        with csv_path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != CSV_COLUMNS:
                raise CatalogError("CSV header must exactly match: " + ", ".join(CSV_COLUMNS))
            for row_number, row in enumerate(reader, start=2):
                try:
                    if None in row or any(value is None for value in row.values()):
                        raise ValueError("wrong number of CSV fields")
                    name = row["name"].strip()
                    if name.casefold() in names:
                        raise ValueError("duplicate venue name")
                    meta = lookup.get(name, {})
                    venues.append(
                        Venue(
                            name=name,
                            latitude=parse_number(row["langtitude"]),
                            longitude=parse_number(row["longtitude"]),
                            price_coffee=parse_number(row["price_coffee"])
                            if row["price_coffee"].strip()
                            else None,
                            price_beer=parse_number(row["price_beer"])
                            if row["price_beer"].strip()
                            else None,
                            sitting_outside=parse_bool(row["sitting_outside"]),
                            stars=parse_number(row["stars"]),
                            category=meta.get("category", "unknown"),
                            address=meta.get("address", ""),
                            source_url=meta.get("source_url", ""),
                        )
                    )
                    names.add(name.casefold())
                except (ValueError, TypeError, ValidationError, AttributeError) as exc:
                    raise CatalogError(f"Invalid CSV row {row_number}: {exc}") from exc
        if not venues:
            raise CatalogError("The CSV contains no venues")
        return venues
    except OSError as exc:
        raise file_access_error("CSV", csv_path, exc) from exc
    except UnicodeError as exc:
        raise CatalogError(f"CSV file '{csv_path}' must be UTF-8 encoded") from exc
    except csv.Error as exc:
        raise CatalogError(f"Invalid CSV in '{csv_path}': {exc}") from exc


def filter_venues(
    venues: list[Venue],
    radius_km: float = RADIUS_KM,
    center_lat: float = CENTER_LAT,
    center_lon: float = CENTER_LON,
) -> FilterResult:
    selected_area = Area.from_search(
        SearchArea(latitude=center_lat, longitude=center_lon, radius_km=radius_km)
    )
    included, excluded = [], []
    for venue in venues:
        distance = haversine_km(center_lat, center_lon, venue.latitude, venue.longitude)
        point = venue.model_copy(update={"distance_km": distance})
        # Compare the unrounded distance. Points on the boundary are included.
        (included if distance <= radius_km else excluded).append(point)
    return FilterResult(
        area=selected_area,
        total_entries=len(venues),
        venues=sorted(included, key=lambda item: item.distance_km),
        excluded=sorted(excluded, key=lambda item: item.distance_km),
        data_notice=DATA_NOTICE,
    )


def load_and_filter(settings: Settings, area: SearchArea | None = None) -> FilterResult:
    area = area or SearchArea()
    return filter_venues(
        load_venues(settings.data_path, settings.metadata_path),
        radius_km=area.radius_km,
        center_lat=area.latitude,
        center_lon=area.longitude,
    )
