"""Unit and pipeline tests for the demand prediction engine."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from data.generate_data import generate_datasets
from modules.config import (
    AppConfig,
    ConstraintsConfig,
    DatabaseConfig,
    DataConfig,
    DemandConfig,
    DemandThresholds,
    ScoringConfig,
)
from modules.database import ParkingLot
from modules.prediction import (
    DEMAND_CLASSES,
    DemandPredictor,
    engineer_history_features,
    label_occupancy_rate,
)
from scripts.train_model import train_and_evaluate


def _sample_lot(occupied: int = 30, total: int = 100) -> ParkingLot:
    return ParkingLot(
        lot_id=1,
        name="Test Lot",
        area="City Center Mall",
        latitude=12.97,
        longitude=77.59,
        total_slots=total,
        occupied_slots=occupied,
        price_per_hour=40.0,
        distance_m=150.0,
        vehicle_types=("car", "bike"),
        dedicated_bays=("car",),
        is_open=True,
    )


def test_label_occupancy_rate() -> None:
    thresh = DemandThresholds(low_max=0.40, medium_max=0.75)
    assert label_occupancy_rate(0.20, thresh) == "Low"
    assert label_occupancy_rate(0.40, thresh) == "Medium"
    assert label_occupancy_rate(0.75, thresh) == "Medium"
    assert label_occupancy_rate(0.90, thresh) == "High"


def test_rule_based_fallback_when_model_missing(tmp_path: Path) -> None:
    thresh = DemandThresholds(low_max=0.40, medium_max=0.75)
    predictor = DemandPredictor(
        model_path=tmp_path / "nonexistent.pkl",
        thresholds=thresh,
        meta_path=tmp_path / "nonexistent_meta.json",
    )
    assert predictor.using_fallback is True

    pred = predictor.predict(
        _sample_lot(occupied=85, total=100), target_time=datetime(2026, 6, 3, 18, 0)
    )
    assert pred.used_fallback is True
    assert pred.level in DEMAND_CLASSES
    assert sum(pred.probabilities.values()) == pytest.approx(1.0)
    assert 0.0 <= pred.demand_risk <= 1.0


def test_feature_engineering_has_no_target_leakage() -> None:
    df = pd.DataFrame(
        [
            {
                "lot_id": 1,
                "timestamp": f"2026-06-01T{h:02d}:00",
                "occupied_slots": h * 5,
                "total_slots": 100,
                "occupancy_rate": round((h * 5) / 100.0, 4),
                "hour": h,
                "minute_bucket": 0,
                "day_of_week": 0,
                "is_weekend": 0,
                "is_peak_hour": 0,
            }
            for h in range(5)
        ]
    )
    feat = engineer_history_features(df)
    # Row with hour=2 has lag_occupancy_1h from index 0 (0.00) and rolling mean from shifted prior
    first = feat.iloc[0]
    assert first["lag_occupancy_1h"] == pytest.approx(0.0)
    assert first["rolling_mean_3h"] < first["occupancy_rate"]


def test_training_pipeline_beats_baseline(tmp_path: Path) -> None:
    parking_csv = tmp_path / "parking_data.csv"
    history_csv = tmp_path / "historical_occupancy.csv"
    model_path = tmp_path / "demand_model.pkl"
    meta_path = tmp_path / "demand_model_meta.json"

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
            model_path=model_path,
            meta_path=meta_path,
        ),
        data=DataConfig(
            seed=42,
            n_lots=4,
            history_days=14,
            parking_csv_path=parking_csv,
            history_csv_path=history_csv,
        ),
        database=DatabaseConfig(path=tmp_path / "parking.db"),
        base_dir=tmp_path,
    )

    p_df, h_df = generate_datasets(cfg)
    p_df.to_csv(parking_csv, index=False)
    h_df.to_csv(history_csv, index=False)

    meta = train_and_evaluate(cfg, generate_plots=False)
    assert model_path.exists()
    assert meta_path.exists()
    assert meta["metrics"]["accuracy"] > meta["metrics"]["baseline_accuracy"]
    assert meta["metrics"]["macro_f1"] > meta["metrics"]["baseline_macro_f1"]

    predictor = DemandPredictor(model_path=model_path, thresholds=cfg.demand.thresholds)
    assert predictor.using_fallback is False
    pred = predictor.predict(_sample_lot(occupied=50, total=100))
    assert pred.used_fallback is False
    assert pred.level in DEMAND_CLASSES
    assert sum(pred.probabilities.values()) == pytest.approx(1.0, abs=1e-2)
