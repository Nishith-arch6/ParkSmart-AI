"""Unit tests for AvailabilityManager and change notifications."""

from __future__ import annotations

from pathlib import Path

import pytest

from modules.availability import AvailabilityManager
from modules.database import ParkingDatabase


def _setup_mgr(tmp_path: Path) -> tuple[AvailabilityManager, int]:
    db = ParkingDatabase(tmp_path / "avail.db")
    lot = db.create_lot(
        name="Campus Gate",
        area="University Campus",
        latitude=12.98,
        longitude=77.58,
        total_slots=20,
        occupied_slots=10,
        price_per_hour=20.0,
        distance_m=120.0,
        vehicle_types=("car", "bike"),
        dedicated_bays=("car",),
    )
    return AvailabilityManager(db), lot.lot_id


def test_occupy_release_and_listener_notification(tmp_path: Path) -> None:
    mgr, lot_id = _setup_mgr(tmp_path)
    events: list[int | None] = []
    mgr.register_listener(events.append)

    updated = mgr.occupy_slot(lot_id, "car", count=2)
    assert updated.occupied_slots == 12
    assert updated.available_slots == 8
    assert events == [lot_id]

    released = mgr.release_slot(lot_id, "car", count=1)
    assert released.occupied_slots == 11
    assert events == [lot_id, lot_id]


def test_over_capacity_and_negative_count_rejected(tmp_path: Path) -> None:
    mgr, lot_id = _setup_mgr(tmp_path)

    with pytest.raises(ValueError):
        mgr.occupy_slot(lot_id, "car", count=0)

    with pytest.raises(ValueError):
        mgr.update_occupancy(lot_id, 25)
