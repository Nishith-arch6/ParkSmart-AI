"""Integration tests for FastAPI REST endpoints and SQLAlchemy analytics."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import create_app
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


def test_api_recommendation_replan_admin_and_analytics(tmp_path: Path) -> None:
    cfg_path = _write_temp_config(tmp_path)
    api = create_app(cfg_path)
    client = TestClient(api)

    # Health & metadata
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["lots_count"] == 4
    assert "simulated" in health.json()["simulated_data_notice"].lower()

    # Lots & presets
    lots_resp = client.get("/api/lots")
    assert lots_resp.status_code == 200
    assert len(lots_resp.json()) == 4

    # Recommendation
    rec_resp = client.post(
        "/api/recommendations",
        json={"vehicle_type": "car", "area": "All Areas", "persist": True},
    )
    assert rec_resp.status_code == 200
    rec_data = rec_resp.json()
    assert rec_data["best"] is not None
    top_lot_id = rec_data["best"]["lot"]["lot_id"]
    rec_id = rec_data["rec_id"]

    # Simulate top lot becoming full -> triggers re-planning & promotes alternative
    sim_resp = client.post(f"/api/lots/{top_lot_id}/simulate-full")
    assert sim_resp.status_code == 200
    assert sim_resp.json()["available_slots"] == 0

    replan_resp = client.post(
        "/api/recommendations",
        json={
            "vehicle_type": "car",
            "area": "All Areas",
            "active_lot_id": top_lot_id,
            "persist": False,
        },
    )
    assert replan_resp.status_code == 200
    replan_data = replan_resp.json()
    assert replan_data["best"] is not None
    assert replan_data["best"]["lot"]["lot_id"] != top_lot_id
    assert "Automatically promoted" in replan_data["replan_notice"]

    # Feedback & History
    fb_resp = client.post(
        "/api/feedback",
        json={"rec_id": rec_id, "rating": 5, "accepted": True, "comment": "Smooth entry"},
    )
    assert fb_resp.status_code == 200

    hist_resp = client.get("/api/history")
    assert hist_resp.status_code == 200
    assert len(hist_resp.json()["entries"]) == 1
    assert hist_resp.json()["summary"]["average_rating"] == 5.0

    # Admin create, update, delete
    create_resp = client.post(
        "/api/lots",
        json={
            "name": "API Test Annex",
            "area": "Commercial Hub",
            "latitude": 12.975,
            "longitude": 77.605,
            "total_slots": 60,
            "occupied_slots": 15,
            "price_per_hour": 35.0,
            "distance_m": 210.0,
            "vehicle_types": ["car", "ev"],
            "dedicated_bays": ["ev"],
        },
    )
    assert create_resp.status_code == 201
    created_id = create_resp.json()["lot_id"]

    patch_resp = client.patch(f"/api/lots/{created_id}", json={"is_open": False})
    assert patch_resp.status_code == 200
    assert patch_resp.json()["is_open"] is False

    del_resp = client.delete(f"/api/lots/{created_id}")
    assert del_resp.status_code == 200

    # Analytics
    analytics_resp = client.get("/api/analytics")
    assert analytics_resp.status_code == 200
    analytics = analytics_resp.json()
    assert len(analytics["hourly_profile"]) > 0
    assert len(analytics["weekday_profile"]) > 0
    assert len(analytics["area_summary"]) > 0
