"""Strict CSV loading and deterministic geospatial filtering. No model does distance math."""

import csv
import json
from math import asin, cos, isfinite, radians, sin, sqrt
from pathlib import Path

from pydantic import ValidationError

from app.config import CENTER_LAT, CENTER_LON, RADIUS_KM, Settings
from app.schemas import FilterResult, Venue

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


def load_venues(csv_path: Path, metadata_path: Path) -> list[Venue]:
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        lookup = metadata["venues"]
        if not isinstance(lookup, dict):
            raise ValueError("metadata.venues must be an object")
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
    except CatalogError:
        raise
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise CatalogError(
            "Cannot read the CSV or its metadata; check the configured files"
        ) from exc


def filter_venues(
    venues: list[Venue],
    radius_km: float = RADIUS_KM,
    center_lat: float = CENTER_LAT,
    center_lon: float = CENTER_LON,
) -> FilterResult:
    if not isfinite(radius_km) or radius_km < 0:
        raise ValueError("radius_km must be finite and non-negative")
    included, excluded = [], []
    for venue in venues:
        distance = haversine_km(center_lat, center_lon, venue.latitude, venue.longitude)
        point = venue.model_copy(update={"distance_km": distance})
        # Compare the unrounded distance. Points on the boundary are included.
        (included if distance <= radius_km else excluded).append(point)
    from app.schemas import Area

    return FilterResult(
        area=Area(latitude=center_lat, longitude=center_lon, radius_km=radius_km),
        total_entries=len(venues),
        venues=sorted(included, key=lambda item: item.distance_km),
        excluded=sorted(excluded, key=lambda item: item.distance_km),
        data_notice=DATA_NOTICE,
    )


def load_and_filter(settings: Settings) -> FilterResult:
    return filter_venues(load_venues(settings.data_path, settings.metadata_path))
