import csv
import json
from collections import Counter
from math import degrees

import pytest

from app.catalog import (
    CSV_COLUMNS,
    EARTH_RADIUS_KM,
    CatalogError,
    filter_venues,
    haversine_km,
    load_and_filter,
    load_venues,
)
from app.config import Settings
from app.schemas import Venue


def point(name, latitude, longitude=0):
    return Venue(
        name=name, latitude=latitude, longitude=longitude, sitting_outside=False, stars=4.8
    )


def test_supplied_dataset_has_exact_schema_and_five_each():
    settings = Settings(_env_file=None)
    with settings.data_path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == CSV_COLUMNS
        assert len(list(reader)) == 10
    result = load_and_filter(settings)
    assert result.total_entries == 10
    assert Counter(v.category for v in result.venues) == {"cafe": 5, "bar": 5}
    assert not result.excluded
    assert max(v.distance_km for v in result.venues) < 2
    assert result.venues[0].name == "Jigger & Spoon"
    assert result.venues[0].price_coffee is None
    assert "illustrative" in result.data_notice


def test_haversine_known_distances_and_symmetry():
    assert haversine_km(0, 0, 0, 0) == 0
    assert haversine_km(0, 0, 0, 1) == pytest.approx(111.19508, abs=1e-5)
    assert haversine_km(0, 0, 0, 180) == pytest.approx(20015.11444, abs=1e-4)
    assert haversine_km(48, 9, 49, 8) == haversine_km(49, 8, 48, 9)


def test_inside_outside_and_just_beyond_boundary_are_not_rounded():
    rows = [
        point("center", 0),
        point("inside", degrees(9.999 / EARTH_RADIUS_KM)),
        point("outside", degrees(10.000001 / EARTH_RADIUS_KM)),
        point("far", 1),
    ]
    result = filter_venues(rows, center_lat=0, center_lon=0)
    assert [v.name for v in result.venues] == ["center", "inside"]
    assert [v.name for v in result.excluded] == ["outside", "far"]
    assert result.total_entries == 4
    assert rows[1].distance_km == 0  # Filtering does not mutate input records.


def test_exact_boundary_is_included():
    boundary = point("boundary", 0.1)
    exact_radius = haversine_km(0, 0, boundary.latitude, boundary.longitude)
    result = filter_venues([boundary], radius_km=exact_radius, center_lat=0, center_lon=0)
    assert [v.name for v in result.venues] == ["boundary"]


def write_fixture(tmp_path, row, header=CSV_COLUMNS):
    csv_path = tmp_path / "test.csv"
    metadata_path = tmp_path / "test.json"
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        if row is not None:
            writer.writerow(row)
    metadata_path.write_text(json.dumps({"venues": {}}), encoding="utf-8")
    return csv_path, metadata_path


def test_decimal_comma_utf8_null_price_and_boolean(tmp_path):
    files = write_fixture(tmp_path, ["Café", "48,7803", "9,1728", "3,20", "", "false", "4,8 /5"])
    (venue,) = load_venues(*files)
    assert venue.name == "Café"
    assert venue.latitude == 48.7803
    assert venue.price_coffee == 3.2
    assert venue.price_beer is None
    assert venue.sitting_outside is False
    assert venue.stars == 4.8
    assert venue.category == "unknown"


@pytest.mark.parametrize(
    ("index", "value"),
    [
        (0, ""),
        (1, "nan"),
        (1, "91"),
        (2, "181"),
        (3, "-1"),
        (3, "inf"),
        (5, "yes"),
        (5, ""),
        (6, "5.1"),
        (6, "nan"),
    ],
)
def test_invalid_csv_values_are_rejected(tmp_path, index, value):
    row = ["Cafe", "48.78", "9.17", "3.2", "", "true", "4.8"]
    row[index] = value
    files = write_fixture(tmp_path, row)
    with pytest.raises(CatalogError, match="row 2"):
        load_venues(*files)


def test_invalid_header_empty_csv_and_extra_fields(tmp_path):
    files = write_fixture(tmp_path, None, header=["name", "latitude"])
    with pytest.raises(CatalogError, match="header"):
        load_venues(*files)
    files = write_fixture(tmp_path, None)
    with pytest.raises(CatalogError, match="no venues"):
        load_venues(*files)
    files = write_fixture(tmp_path, ["Cafe", "48", "9", "3", "5", "true", "4.8", "extra"])
    with pytest.raises(CatalogError, match="fields"):
        load_venues(*files)


def test_metadata_matches_csv_names_and_rating_snapshots():
    settings = Settings(_env_file=None)
    venues = load_venues(settings.data_path, settings.metadata_path)
    metadata = json.loads(settings.metadata_path.read_text())
    assert set(metadata["venues"]) == {v.name for v in venues}
    for venue in venues:
        source = metadata["venues"][venue.name]
        assert venue.stars == source["rating_source"]["stars"]
        assert venue.source_url.startswith("https://www.stuttgart-tourist.de/")


@pytest.mark.parametrize("kind", ["csv", "metadata"])
def test_missing_file_identifies_exact_path(tmp_path, kind):
    csv_path, metadata_path = write_fixture(
        tmp_path, ["Cafe", "48.78", "9.17", "3.2", "", "true", "4.8"]
    )
    missing = csv_path if kind == "csv" else metadata_path
    missing.unlink()
    with pytest.raises(CatalogError, match="file not found") as error:
        load_venues(csv_path, metadata_path)
    assert str(missing) in str(error.value)


@pytest.mark.parametrize("kind", ["csv", "metadata"])
def test_permission_error_has_path_and_nonroot_selinux_guidance(tmp_path, monkeypatch, kind):
    from pathlib import Path

    csv_path, metadata_path = write_fixture(
        tmp_path, ["Cafe", "48.78", "9.17", "3.2", "", "true", "4.8"]
    )
    denied = csv_path if kind == "csv" else metadata_path
    real_open = Path.open

    def open_with_denial(path, *args, **kwargs):
        if path == denied:
            raise PermissionError(13, "Permission denied", str(path))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_with_denial)
    with pytest.raises(CatalogError, match="Permission denied") as error:
        load_venues(csv_path, metadata_path)
    assert str(denied) in str(error.value)
    assert "nonroot" in str(error.value)
    assert "ro,Z" in str(error.value)
    assert isinstance(error.value.__cause__, PermissionError)


@pytest.mark.parametrize("content", ["[]", "{}", '{"venues": []}'])
def test_invalid_metadata_schema_is_distinct_from_file_access(tmp_path, content):
    csv_path, metadata_path = write_fixture(tmp_path, None)
    metadata_path.write_text(content, encoding="utf-8")
    with pytest.raises(CatalogError, match="must contain a 'venues' object"):
        load_venues(csv_path, metadata_path)


def test_invalid_metadata_json_reports_line_and_column(tmp_path):
    csv_path, metadata_path = write_fixture(tmp_path, None)
    metadata_path.write_text('{\n "venues": INVALID\n}', encoding="utf-8")
    with pytest.raises(CatalogError, match="Invalid JSON") as error:
        load_venues(csv_path, metadata_path)
    assert "line 2, column" in str(error.value)
    assert str(metadata_path) in str(error.value)


def test_metadata_utf8_bom_is_supported(tmp_path):
    csv_path, metadata_path = write_fixture(
        tmp_path, ["Cafe", "48.78", "9.17", "3.2", "", "true", "4.8"]
    )
    metadata_path.write_text('{"venues": {}}', encoding="utf-8-sig")
    assert len(load_venues(csv_path, metadata_path)) == 1
