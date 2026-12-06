"""Unit tests for the AlternativePlanner fallback logic."""

from __future__ import annotations

from modules.alternative import AlternativePlanner
from modules.database import ParkingLot
from modules.prediction import DemandPrediction
from modules.recommendation import ScoreBreakdown, ScoredLot


def _scored(lot_id: int, rank: int, score: float) -> ScoredLot:
    lot = ParkingLot(
        lot_id=lot_id,
        name=f"Lot {lot_id}",
        area="City Center Mall",
        latitude=12.97,
        longitude=77.59,
        total_slots=50,
        occupied_slots=10,
        price_per_hour=30.0,
        distance_m=150.0,
        vehicle_types=("car",),
        dedicated_bays=("car",),
        is_open=True,
    )
    return ScoredLot(
        rank=rank,
        lot=lot,
        available_for_vehicle=40,
        score=score,
        breakdown=ScoreBreakdown(0.25, 0.20, 0.16, 0.15, 0.09, 0.0),
        demand=DemandPrediction("Low", {"Low": 0.8, "Medium": 0.15, "High": 0.05}, 0.1, True),
    )


def test_selection_unavailable_promotes_top_alternative() -> None:
    planner = AlternativePlanner()
    ranked = [_scored(2, 1, 0.81), _scored(3, 2, 0.72)]
    res = planner.handle_selection_change(selected_lot_id=1, ranked_lots=ranked)

    assert res.selection_lost is True
    assert res.promoted_lot is not None
    assert res.promoted_lot.lot.lot_id == 2
    assert [a.lot.lot_id for a in res.alternatives] == [3]
    assert "promoted Lot 2" in res.message


def test_selection_still_valid_keeps_lot() -> None:
    planner = AlternativePlanner()
    ranked = [_scored(1, 1, 0.88), _scored(2, 2, 0.77)]
    res = planner.handle_selection_change(selected_lot_id=1, ranked_lots=ranked)

    assert res.selection_lost is False
    assert res.promoted_lot is not None
    assert res.promoted_lot.lot.lot_id == 1
    assert res.message == ""


def test_selection_lost_with_no_alternatives() -> None:
    planner = AlternativePlanner()
    res = planner.handle_selection_change(selected_lot_id=1, ranked_lots=[])

    assert res.selection_lost is True
    assert res.promoted_lot is None
    assert "no alternative lots" in res.message
