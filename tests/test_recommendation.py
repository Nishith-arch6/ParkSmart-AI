"""Unit tests for configuration validation and the recommendation engine."""

from __future__ import annotations

from pathlib import Path

import pytest

from modules.config import load_config, validate_weights
from modules.database import ParkingLot
from modules.prediction import DemandPrediction
from modules.recommendation import RecommendationEngine


def _make_lot(
    lot_id: int,
    *,
    name: str | None = None,
    area: str = "City Center Mall",
    total_slots: int = 100,
    occupied_slots: int = 40,
    price_per_hour: float = 30.0,
    distance_m: float = 200.0,
    vehicle_types: tuple[str, ...] = ("car", "bike"),
    dedicated_bays: tuple[str, ...] = ("car",),
    is_open: bool = True,
) -> ParkingLot:
    return ParkingLot(
        lot_id=lot_id,
        name=name or f"Lot {lot_id}",
        area=area,
        latitude=12.97,
        longitude=77.59,
        total_slots=total_slots,
        occupied_slots=occupied_slots,
        price_per_hour=price_per_hour,
        distance_m=distance_m,
        vehicle_types=vehicle_types,
        dedicated_bays=dedicated_bays,
        is_open=is_open,
    )


def _demand(level: str = "Low", risk: float = 0.1) -> DemandPrediction:
    return DemandPrediction(
        level=level,
        probabilities={"Low": 0.8, "Medium": 0.15, "High": 0.05},
        demand_risk=risk,
        used_fallback=True,
    )


def test_validate_weights_valid_and_invalid() -> None:
    valid = {
        "distance": 0.30,
        "price": 0.25,
        "availability": 0.20,
        "vehicle_match": 0.15,
        "demand_risk": 0.10,
    }
    assert sum(validate_weights(valid).values()) == pytest.approx(1.0)

    with pytest.raises(ValueError, match="sum to 1.0"):
        validate_weights({**valid, "distance": 0.50})

    with pytest.raises(ValueError, match="non-negative"):
        validate_weights({**valid, "distance": -0.10, "price": 0.65})


def test_config_fails_fast_on_invalid_weights(tmp_path: Path) -> None:
    bad_yaml = tmp_path / "settings.yaml"
    bad_yaml.write_text(
        """
scoring:
  weights:
    distance: 0.5
    price: 0.5
    availability: 0.2
    vehicle_match: 0.1
    demand_risk: 0.1
  top_k: 5
constraints:
  max_distance_m: 1000
  max_price_per_hour: 100
demand:
  thresholds:
    low_max: 0.4
    medium_max: 0.75
  model_path: models/demand_model.pkl
data:
  seed: 42
  n_lots: 5
  history_days: 10
database:
  path: database/parking.db
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="sum to 1.0"):
        load_config(bad_yaml)


def test_full_and_closed_lots_never_recommended() -> None:
    engine = RecommendationEngine()
    lots = [
        _make_lot(1, name="Full Lot", total_slots=50, occupied_slots=50, distance_m=50.0),
        _make_lot(2, name="Closed Lot", total_slots=50, occupied_slots=10, is_open=False),
        _make_lot(3, name="Available Lot", total_slots=50, occupied_slots=20, distance_m=300.0),
    ]
    demand_map = {lot.lot_id: _demand() for lot in lots}
    weights = {
        "distance": 0.30,
        "price": 0.25,
        "availability": 0.20,
        "vehicle_match": 0.15,
        "demand_risk": 0.10,
    }
    ranked = engine.rank_lots(
        lots,
        vehicle_type="car",
        weights=weights,
        demand_by_lot=demand_map,
        max_distance_m=1500,
        max_price_per_hour=200,
    )
    assert len(ranked) == 1
    assert ranked[0].lot.lot_id == 3


def test_identical_lots_score_identically() -> None:
    engine = RecommendationEngine()
    lot_a = _make_lot(1, name="Lot A", distance_m=200.0, price_per_hour=30.0)
    lot_b = _make_lot(2, name="Lot B", distance_m=200.0, price_per_hour=30.0)
    demand_map = {1: _demand("Medium", 0.5), 2: _demand("Medium", 0.5)}
    weights = {
        "distance": 0.30,
        "price": 0.25,
        "availability": 0.20,
        "vehicle_match": 0.15,
        "demand_risk": 0.10,
    }
    ranked = engine.rank_lots(
        [lot_a, lot_b],
        vehicle_type="car",
        weights=weights,
        demand_by_lot=demand_map,
        max_distance_m=1500,
        max_price_per_hour=200,
    )
    assert len(ranked) == 2
    assert ranked[0].score == ranked[1].score


def test_single_candidate_zero_range_normalization() -> None:
    engine = RecommendationEngine()
    only_lot = _make_lot(1, distance_m=450.0, price_per_hour=50.0, occupied_slots=25)
    weights = {
        "distance": 0.30,
        "price": 0.25,
        "availability": 0.20,
        "vehicle_match": 0.15,
        "demand_risk": 0.10,
    }
    ranked = engine.rank_lots(
        [only_lot],
        vehicle_type="car",
        weights=weights,
        demand_by_lot={1: _demand("Low", 0.0)},
        max_distance_m=1000,
        max_price_per_hour=100,
    )
    assert len(ranked) == 1
    # distance=0.30 + price=0.25 + avail=0.20*0.75(0.15) + vehicle=0.15 + demand=0.10 = 0.95
    assert ranked[0].score == pytest.approx(0.95)


def test_all_lots_full_and_invalid_vehicle_type() -> None:
    engine = RecommendationEngine()
    full_lot = _make_lot(1, total_slots=20, occupied_slots=20)
    weights = {
        "distance": 0.30,
        "price": 0.25,
        "availability": 0.20,
        "vehicle_match": 0.15,
        "demand_risk": 0.10,
    }
    ranked = engine.rank_lots(
        [full_lot],
        vehicle_type="car",
        weights=weights,
        demand_by_lot={1: _demand()},
        max_distance_m=1500,
        max_price_per_hour=200,
    )
    assert ranked == []

    with pytest.raises(ValueError, match="Unsupported vehicle_type"):
        engine.rank_lots(
            [full_lot],
            vehicle_type="helicopter",
            weights=weights,
            demand_by_lot={1: _demand()},
            max_distance_m=1500,
            max_price_per_hour=200,
        )
