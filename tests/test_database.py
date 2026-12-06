"""Database repository unit and transactional integrity tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from modules.database import ParkingDatabase


def test_create_update_delete_and_feedback_adjustments(tmp_path: Path) -> None:
    db = ParkingDatabase(tmp_path / "test.db")
    lot = db.create_lot(
        name="Plaza Central",
        area="Commercial Hub",
        latitude=12.975,
        longitude=77.605,
        total_slots=40,
        occupied_slots=10,
        price_per_hour=35.0,
        distance_m=180.0,
        vehicle_types=("car", "ev"),
        dedicated_bays=("car", "ev"),
    )
    assert lot.available_slots == 30
    assert len(db.get_vehicle_slots(lot.lot_id)) == 2
    assert len(db.get_recent_occupancy_logs(lot.lot_id)) == 1

    rec_id = db.record_recommendation(
        vehicle_type="car",
        destination_area="Commercial Hub",
        weights={
            "distance": 0.3,
            "price": 0.25,
            "availability": 0.2,
            "vehicle_match": 0.15,
            "demand_risk": 0.1,
        },
        recommended_lot_id=lot.lot_id,
        score=0.85,
        predicted_demand="Low",
    )
    db.record_feedback(rec_id=rec_id, rating=5, accepted=True, comment="Great spot")
    adjustments = db.get_feedback_lot_adjustments()
    assert adjustments[lot.lot_id] == pytest.approx(0.03)

    hist = db.get_recommendation_history()
    assert len(hist) == 1
    assert hist.iloc[0]["comment"] == "Great spot"

    assert db.delete_lot(lot.lot_id) is True
    assert db.get_lot(lot.lot_id) is None


def test_parameterized_area_query_resists_sql_injection(tmp_path: Path) -> None:
    db = ParkingDatabase(tmp_path / "sqli.db")
    db.create_lot(
        name="Safe Lot",
        area="City Center Mall",
        latitude=12.97,
        longitude=77.59,
        total_slots=30,
        occupied_slots=5,
        price_per_hour=25.0,
        distance_m=100.0,
        vehicle_types=("car",),
    )
    lots = db.list_lots(area="City Center Mall' OR '1'='1")
    assert lots == []
