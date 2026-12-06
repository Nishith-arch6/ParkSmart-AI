"""Demand prediction engine with scikit-learn inference and rule-based fallback."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from modules.config import DemandThresholds
from modules.database import ParkingLot

DEMAND_CLASSES: tuple[str, ...] = ("Low", "Medium", "High")

FEATURE_COLUMNS: tuple[str, ...] = (
    "lot_id",
    "hour_sin",
    "hour_cos",
    "minute_sin",
    "minute_cos",
    "day_of_week",
    "is_weekend",
    "is_peak_hour",
    "lot_capacity",
    "lag_occupancy_1h",
    "rolling_mean_3h",
)


@dataclass(frozen=True)
class DemandPrediction:
    """Predicted parking demand category, class probabilities, and scalar risk score."""

    level: str
    probabilities: dict[str, float]
    demand_risk: float
    used_fallback: bool


def label_occupancy_rate(rate: float, thresholds: DemandThresholds) -> str:
    """Map numeric occupancy rate in [0, 1] to 'Low', 'Medium', or 'High'."""
    if rate < thresholds.low_max:
        return "Low"
    if rate <= thresholds.medium_max:
        return "Medium"
    return "High"


def engineer_history_features(df: pd.DataFrame) -> pd.DataFrame:
    """Transform raw historical occupancy rows into model-ready feature columns.

    Computes lag and rolling features strictly per lot ordered by timestamp, using only
    past observations (shifted so current occupancy does not leak into features).
    """
    work = df.copy()
    work["timestamp_dt"] = pd.to_datetime(work["timestamp"])
    work = work.sort_values(["lot_id", "timestamp_dt"]).reset_index(drop=True)

    # Shift by 1 step before rolling so current target occupancy is never leaked
    grouped_rate = work.groupby("lot_id")["occupancy_rate"]
    work["lag_occupancy_1h"] = grouped_rate.shift(2)
    work["rolling_mean_3h"] = grouped_rate.transform(
        lambda s: s.shift(1).rolling(window=6, min_periods=1).mean()
    )

    # Drop initial rows lacking 1-hour lag
    work = work.dropna(subset=["lag_occupancy_1h", "rolling_mean_3h"]).reset_index(drop=True)

    hour_angle = 2.0 * np.pi * (work["hour"].astype(float) / 24.0)
    min_angle = 2.0 * np.pi * (work["minute_bucket"].astype(float) / 60.0)

    work["hour_sin"] = np.sin(hour_angle)
    work["hour_cos"] = np.cos(hour_angle)
    work["minute_sin"] = np.sin(min_angle)
    work["minute_cos"] = np.cos(min_angle)
    work["lot_capacity"] = work["total_slots"].astype(float)
    work["day_of_week"] = work["day_of_week"].astype(int)
    work["is_weekend"] = work["is_weekend"].astype(int)
    work["is_peak_hour"] = work["is_peak_hour"].astype(int)
    return work


def build_inference_row(
    lot: ParkingLot,
    recent_rates: list[float] | None = None,
    target_time: datetime | None = None,
) -> pd.DataFrame:
    """Create a single-row feature DataFrame for real-time demand prediction."""
    now = target_time or datetime.now()
    hour = now.hour
    minute_bucket = 0 if now.minute < 30 else 30
    day_of_week = now.weekday()
    is_weekend = int(day_of_week >= 5)
    is_peak_hour = int((9 <= hour <= 20) and (not is_weekend or 12 <= hour <= 21))

    rates = recent_rates if recent_rates else [lot.occupancy_rate]
    lag_1h = float(rates[-2] if len(rates) >= 2 else rates[-1])
    rolling_3h = float(np.mean(rates[-6:]))

    hour_angle = 2.0 * math.pi * (hour / 24.0)
    min_angle = 2.0 * math.pi * (minute_bucket / 60.0)

    row = {
        "lot_id": int(lot.lot_id),
        "hour_sin": math.sin(hour_angle),
        "hour_cos": math.cos(hour_angle),
        "minute_sin": math.sin(min_angle),
        "minute_cos": math.cos(min_angle),
        "day_of_week": day_of_week,
        "is_weekend": is_weekend,
        "is_peak_hour": is_peak_hour,
        "lot_capacity": float(lot.total_slots),
        "lag_occupancy_1h": lag_1h,
        "rolling_mean_3h": rolling_3h,
    }
    return pd.DataFrame([row], columns=list(FEATURE_COLUMNS))


class DemandPredictor:
    """Inference wrapper for the trained Random Forest model with rule-based fallback."""

    def __init__(
        self,
        model_path: str | Path,
        thresholds: DemandThresholds,
        meta_path: str | Path | None = None,
    ) -> None:
        self.model_path = Path(model_path)
        self.meta_path = Path(meta_path) if meta_path is not None else None
        self.thresholds = thresholds
        self.model: Any | None = None
        self.metadata: dict[str, Any] = {}
        self.using_fallback: bool = True
        self.reload()

    def reload(self) -> None:
        """Load serialized model and metadata if available; otherwise activate fallback mode."""
        if self.model_path.exists():
            self.model = joblib.load(self.model_path)
            self.using_fallback = False
        else:
            self.model = None
            self.using_fallback = True

        if self.meta_path is not None and self.meta_path.exists():
            with self.meta_path.open("r", encoding="utf-8") as fh:
                self.metadata = json.load(fh)
        else:
            self.metadata = {}

    def _rule_based_predict(
        self,
        lot: ParkingLot,
        recent_rates: list[float] | None = None,
        target_time: datetime | None = None,
    ) -> DemandPrediction:
        now = target_time or datetime.now()
        base = lot.occupancy_rate
        if recent_rates:
            base = 0.65 * lot.occupancy_rate + 0.35 * float(np.mean(recent_rates[-6:]))
        if 9 <= now.hour <= 20:
            base = min(1.0, base + 0.06)

        level = label_occupancy_rate(base, self.thresholds)
        if level == "Low":
            probs = {"Low": 0.75, "Medium": 0.20, "High": 0.05}
        elif level == "Medium":
            probs = {"Low": 0.20, "Medium": 0.60, "High": 0.20}
        else:
            probs = {"Low": 0.05, "Medium": 0.20, "High": 0.75}

        risk = round(probs["Medium"] * 0.5 + probs["High"] * 1.0, 4)
        return DemandPrediction(
            level=level,
            probabilities=probs,
            demand_risk=risk,
            used_fallback=True,
        )

    def predict(
        self,
        lot: ParkingLot,
        recent_rates: list[float] | None = None,
        target_time: datetime | None = None,
    ) -> DemandPrediction:
        """Predict parking demand class, probabilities, and scalar risk for a lot."""
        if self.model is None:
            return self._rule_based_predict(lot, recent_rates=recent_rates, target_time=target_time)

        features = build_inference_row(lot, recent_rates=recent_rates, target_time=target_time)
        proba_arr = self.model.predict_proba(features)[0]
        classes = [str(c) for c in self.model.classes_]
        probs = {cls: 0.0 for cls in DEMAND_CLASSES}
        for cls, prob in zip(classes, proba_arr, strict=True):
            if cls in probs:
                probs[cls] = round(float(prob), 4)

        best_level = max(DEMAND_CLASSES, key=lambda c: probs[c])
        demand_risk = round(probs["Medium"] * 0.5 + probs["High"] * 1.0, 4)
        return DemandPrediction(
            level=best_level,
            probabilities=probs,
            demand_risk=demand_risk,
            used_fallback=False,
        )
