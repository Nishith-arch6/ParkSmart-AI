"""Integration tests for ParkingAgent end-to-end perceive->reason->decide->act->feedback."""

from __future__ import annotations

from pathlib import Path

from modules.agent import ParkingAgent
from modules.availability import AvailabilityManager
from modules.config import (
    AppConfig,
    ConstraintsConfig,
    DatabaseConfig,
    DataConfig,
    DemandConfig,
    DemandThresholds,
    ScoringConfig,
)
from modules.database import ParkingDatabase
from modules.prediction import DemandPredictor


def _build_agent(tmp_path: Path) -> ParkingAgent:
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
            n_lots=3,
            history_days=7,
            parking_csv_path=tmp_path / "parking_data.csv",
            history_csv_path=tmp_path / "historical_occupancy.csv",
        ),
        database=DatabaseConfig(path=tmp_path / "agent.db"),
        base_dir=tmp_path,
    )
    db = ParkingDatabase(cfg.database.path)
    db.create_lot(
        name="Lot Alpha",
        area="City Center Mall",
        latitude=12.971,
        longitude=77.594,
        total_slots=50,
        occupied_slots=10,
        price_per_hour=30.0,
        distance_m=100.0,
        vehicle_types=("car", "ev"),
        dedicated_bays=("car", "ev"),
    )
    db.create_lot(
        name="Lot Beta",
        area="City Center Mall",
        latitude=12.972,
        longitude=77.595,
        total_slots=60,
        occupied_slots=20,
        price_per_hour=40.0,
        distance_m=300.0,
        vehicle_types=("car", "bike"),
        dedicated_bays=("car",),
    )
    return ParkingAgent(
        config=cfg,
        db=db,
        availability=AvailabilityManager(db),
        predictor=DemandPredictor(cfg.demand.model_path, cfg.demand.thresholds),
    )


def test_agent_recommend_replan_on_full_and_feedback(tmp_path: Path) -> None:
    agent = _build_agent(tmp_path)

    first = agent.recommend(vehicle_type="car", area="City Center Mall")
    assert first.best is not None
    assert first.best.lot.name == "Lot Alpha"
    assert first.used_fallback_model is True
    assert first.rec_id is not None

    # Cached call when persist=False
    cached = agent.recommend(vehicle_type="car", area="City Center Mall", persist=False)
    assert cached.from_cache is True

    # Mark Lot Alpha full -> invalidates cache and promotes Lot Beta
    agent.availability.update_occupancy(first.best.lot.lot_id, first.best.lot.total_slots)
    replanned = agent.recommend(
        vehicle_type="car",
        area="City Center Mall",
        active_lot_id=first.best.lot.lot_id,
        persist=False,
    )
    assert replanned.from_cache is False
    assert replanned.best is not None
    assert replanned.best.lot.name == "Lot Beta"
    assert "Automatically promoted Lot Beta" in replanned.replan_notice

    # Submit feedback and verify persistence
    fb_id = agent.submit_feedback(rec_id=first.rec_id, rating=5, accepted=True, comment="Smooth")
    assert fb_id > 0
    hist = agent.db.get_recommendation_history()
    assert len(hist) == 1
    assert int(hist.iloc[0]["rating"]) == 5
