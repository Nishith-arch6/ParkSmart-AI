"""Tests for Bengaluru geographical discovery, Place ID deduplication, transparency, and AI routing."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.bengaluru_geo import (
    BENGALURU_LOCALITIES,
    ZONE_ORDER,
    generate_overlapping_grid,
    resolve_locality,
)
from backend.main import create_app
from backend.places_discovery import (
    AVAILABILITY_FULL,
    AVAILABILITY_RECENTLY_UPDATED,
    AVAILABILITY_UNKNOWN,
)
from data.generate_data import generate_datasets
from modules.config import (
    AppConfig,
    ConstraintsConfig,
    DatabaseConfig,
    DataConfig,
    DemandConfig,
    DemandThresholds,
    ScoringConfig,
    load_config,
)


def _write_temp_config(tmp_path: Path) -> Path:
    parking_csv = tmp_path / "parking_data.csv"
    history_csv = tmp_path / "historical_occupancy.csv"
    db_path = tmp_path / "parking.db"

    cfg = AppConfig(
        scoring=ScoringConfig(
            weights={
                "distance": 0.30,
                "price": 0.25,
                "availability": 0.20,
                "vehicle_match": 0.15,
                "demand_risk": 0.10,
            },
            top_k=5,
        ),
        constraints=ConstraintsConfig(max_distance_m=1500, max_price_per_hour=200),
        demand=DemandConfig(
            thresholds=DemandThresholds(low_max=0.40, medium_max=0.75),
            model_path=tmp_path / "missing_model.pkl",
            meta_path=tmp_path / "missing_meta.json",
        ),
        data=DataConfig(
            seed=42,
            n_lots=4,
            history_days=7,
            parking_csv_path=parking_csv,
            history_csv_path=history_csv,
        ),
        database=DatabaseConfig(path=db_path),
        base_dir=tmp_path,
    )
    p_df, h_df = generate_datasets(cfg)
    p_df.to_csv(parking_csv, index=False)
    h_df.to_csv(history_csv, index=False)

    yaml_path = tmp_path / "settings.yaml"
    yaml_path.write_text(
        f"""
scoring:
  weights:
    distance: 0.30
    price: 0.25
    availability: 0.20
    vehicle_match: 0.15
    demand_risk: 0.10
  top_k: 5
constraints:
  max_distance_m: 1500
  max_price_per_hour: 200
demand:
  thresholds:
    low_max: 0.40
    medium_max: 0.75
  model_path: { (tmp_path / "missing_model.pkl").as_posix() }
  meta_path: { (tmp_path / "missing_meta.json").as_posix() }
data:
  seed: 42
  n_lots: 4
  history_days: 7
  parking_csv_path: { parking_csv.as_posix() }
  history_csv_path: { history_csv.as_posix() }
database:
  path: { db_path.as_posix() }
""",
        encoding="utf-8",
    )
    load_config(yaml_path)
    return yaml_path


def test_all_seven_bengaluru_zones_and_localities_defined() -> None:
    zones = {loc.zone for loc in BENGALURU_LOCALITIES}
    assert zones == set(ZONE_ORDER)
    assert len(BENGALURU_LOCALITIES) == 28
    assert resolve_locality("indiranagar") is not None
    assert resolve_locality("Electronic City") is not None
    assert resolve_locality("ITPL") is not None


def test_overlapping_grid_generation_covers_viewport() -> None:
    cells = generate_overlapping_grid(12.9756, 77.6066, 2000, max_cells=4)
    assert len(cells) == 4
    # Neighboring cell centers are closer than sum of radii -> overlapping coverage
    assert cells[0].radius_m > 1000


def test_google_places_grid_deduplication_and_unknown_transparency(
    tmp_path: Path, monkeypatch
) -> None:
    cfg_path = _write_temp_config(tmp_path)
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "test-fake-key")

    # Simulate two cells returning an overlapping Place ID ("gplace_dup") plus a unique one
    call_count = 0

    def fake_nearby(_api_key: str, cell, max_results: int = 20):
        nonlocal call_count
        call_count += 1
        return [
            {
                "id": "gplace_dup",
                "displayName": {"text": "MG Road Plaza Parking"},
                "formattedAddress": "MG Road, Bengaluru",
                "location": {"latitude": 12.9756, "longitude": 77.6066},
                "types": ["parking"],
                "businessStatus": "OPERATIONAL",
                "currentOpeningHours": {"openNow": True},
            },
            {
                "id": f"gplace_cell_{call_count}",
                "displayName": {"text": f"Cell {call_count} Metro Bay"},
                "formattedAddress": "Brigade Road, Bengaluru",
                "location": {"latitude": cell.latitude, "longitude": cell.longitude},
                "types": ["parking"],
                "businessStatus": "OPERATIONAL",
                "currentOpeningHours": {"openNow": True},
            },
        ]

    api = create_app(cfg_path)
    client = TestClient(api)

    with patch("backend.places_discovery._query_google_places_nearby", side_effect=fake_nearby):
        resp = client.post(
            "/api/bengaluru/discover",
            json={"locality_id": "mg-road", "radius_m": 1800, "page": 1, "page_size": 30},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "google_places_new"
    assert body["grid_cells_searched"] == 4
    place_ids = [f["place_id"] for f in body["facilities"]]
    # Deduplicated: gplace:gplace_dup appears exactly once
    assert place_ids.count("gplace:gplace_dup") == 1
    assert len(place_ids) == len(set(place_ids))

    dup_fac = next(f for f in body["facilities"] if f["place_id"] == "gplace:gplace_dup")
    # Never invent vacant slot numbers for Google Places
    assert dup_fac["availability_status"] == AVAILABILITY_UNKNOWN
    assert dup_fac["available_slots"] is None

    # Second identical call hits TTL cache and avoids duplicate upstream calls
    prev_calls = call_count
    with patch("backend.places_discovery._query_google_places_nearby", side_effect=fake_nearby):
        cached_resp = client.post(
            "/api/bengaluru/discover",
            json={"locality_id": "mg-road", "radius_m": 1800, "page": 1, "page_size": 30},
        )
    assert cached_resp.status_code == 200
    assert cached_resp.json()["cache_hit"] is True
    assert call_count == prev_calls


def test_bengaluru_workflow_ai_recommendation_and_replan(tmp_path: Path, monkeypatch) -> None:
    cfg_path = _write_temp_config(tmp_path)
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    api = create_app(cfg_path)
    client = TestClient(api)

    # Mock Overpass to fail quickly so deterministic fallback directory is exercised offline
    with patch(
        "backend.places_discovery._query_osm_overpass_parking",
        side_effect=RuntimeError("offline"),
    ):
        zones_resp = client.get("/api/bengaluru/zones")
        assert zones_resp.status_code == 200
        assert len(zones_resp.json()["zones"]) == 7

        # 1. Discover near user's coordinates (Whitefield)
        rec_resp = client.post(
            "/api/bengaluru/recommend",
            json={
                "latitude": 12.9850,
                "longitude": 77.7360,
                "user_latitude": 12.9850,
                "user_longitude": 77.7360,
                "vehicle_type": "car",
                "radius_m": 3000,
                "max_distance": 6000,
            },
        )
        assert rec_resp.status_code == 200
        rec = rec_resp.json()
        assert rec["best"] is not None
        best_id = rec["best"]["facility"]["place_id"]
        assert rec["best"]["route"]["distance_m"] > 0
        assert rec["best"]["route"]["eta_minutes"] > 0

        # 2. Report best facility as FULL -> triggers AI re-planning and alternative promotion
        upd_resp = client.post(
            "/api/bengaluru/availability",
            json={"place_id": best_id, "availability_status": AVAILABILITY_FULL},
        )
        assert upd_resp.status_code == 200

        replan_resp = client.post(
            "/api/bengaluru/recommend",
            json={
                "latitude": 12.9850,
                "longitude": 77.7360,
                "user_latitude": 12.9850,
                "user_longitude": 77.7360,
                "vehicle_type": "car",
                "radius_m": 3000,
                "max_distance": 6000,
                "active_place_id": best_id,
            },
        )
        assert replan_resp.status_code == 200
        replan = replan_resp.json()
        assert replan["best"] is not None
        assert replan["best"]["facility"]["place_id"] != best_id
        assert "Automatically promoted" in replan["replan_notice"]

        # 3. Report verified slots on another facility -> status becomes RECENTLY UPDATED
        next_id = replan["best"]["facility"]["place_id"]
        manual_resp = client.post(
            "/api/bengaluru/availability",
            json={
                "place_id": next_id,
                "availability_status": AVAILABILITY_RECENTLY_UPDATED,
                "available_slots": 18,
                "total_slots": 80,
                "price_per_hour": 30.0,
            },
        )
        assert manual_resp.status_code == 200
        assert manual_resp.json()["availability_status"] == AVAILABILITY_RECENTLY_UPDATED


def test_every_bengaluru_locality_has_quiet_inner_road_spot(tmp_path: Path, monkeypatch) -> None:
    from backend.bengaluru_directory import BENGALURU_PUBLIC_VENUES, QUIET_ROAD_FACILITY_TYPE

    quiet_by_locality = {
        str(item["locality"]).lower()
        for item in BENGALURU_PUBLIC_VENUES
        if item["type"] == QUIET_ROAD_FACILITY_TYPE
    }
    for loc in BENGALURU_LOCALITIES:
        assert loc.name.lower() in quiet_by_locality, f"Missing quiet road for {loc.name}"

    cfg_path = _write_temp_config(tmp_path)
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    api = create_app(cfg_path)
    client = TestClient(api)
    with patch(
        "backend.places_discovery._query_osm_overpass_parking",
        side_effect=RuntimeError("offline"),
    ):
        resp = client.post(
            "/api/bengaluru/recommend",
            json={
                "locality_id": "indiranagar",
                "vehicle_type": "car",
                "prefer_quiet_roads": True,
            },
        )
    assert resp.status_code == 200
    best = resp.json()["best"]
    assert best is not None
    assert best["facility"]["quiet_score"] >= 0.85
    assert "Low Noise" in best["facility"]["noise_level"]


def test_driving_route_polyline_endpoint_and_google_decoder(tmp_path: Path, monkeypatch) -> None:
    from backend.routes_service import decode_encoded_polyline

    # Standard Google polyline example (~38.5, -120.2 -> 40.7, -120.95 -> 43.252, -126.453)
    decoded = decode_encoded_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
    assert len(decoded) == 3
    assert round(decoded[0][0], 1) == 38.5

    cfg_path = _write_temp_config(tmp_path)
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    api = create_app(cfg_path)
    client = TestClient(api)

    resp = client.post(
        "/api/bengaluru/route",
        json={
            "origin_lat": 12.9756,
            "origin_lon": 77.6066,
            "dest_lat": 12.9783,
            "dest_lon": 77.6387,
            "place_id": "dir:indiranagar-metro",
            "origin_label": "MG Road",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["place_id"] == "dir:indiranagar-metro"
    assert data["origin_label"] == "MG Road"
    assert data["distance_m"] > 0
    assert data["eta_minutes"] > 0
    assert len(data["polyline"]) >= 2
