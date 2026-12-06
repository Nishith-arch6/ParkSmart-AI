"""Reproducible synthetic dataset generator for ParkSmart AI."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# Allow running directly via `python data/generate_data.py`
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from modules.config import DEFAULT_CONFIG_PATH, AppConfig, load_config  # noqa: E402

LOT_CATALOG: list[dict[str, Any]] = [
    {
        "name": "City Mall Lot A",
        "area": "City Center Mall",
        "latitude": 12.9718,
        "longitude": 77.5946,
        "total_slots": 120,
        "price_per_hour": 40.0,
        "distance_m": 120.0,
        "vehicle_types": "car,bike,ev",
        "dedicated_bays": "car,ev",
        "profile": "mall",
    },
    {
        "name": "Metro Plaza Garage",
        "area": "City Center Mall",
        "latitude": 12.9731,
        "longitude": 77.5960,
        "total_slots": 90,
        "price_per_hour": 30.0,
        "distance_m": 250.0,
        "vehicle_types": "car,bike,suv",
        "dedicated_bays": "car,bike",
        "profile": "mall",
    },
    {
        "name": "Central Atrium Deck",
        "area": "City Center Mall",
        "latitude": 12.9704,
        "longitude": 77.5931,
        "total_slots": 70,
        "price_per_hour": 55.0,
        "distance_m": 85.0,
        "vehicle_types": "car,ev,suv",
        "dedicated_bays": "car,ev,suv",
        "profile": "mall",
    },
    {
        "name": "North Gate Campus Lot",
        "area": "University Campus",
        "latitude": 12.9810,
        "longitude": 77.5890,
        "total_slots": 160,
        "price_per_hour": 15.0,
        "distance_m": 180.0,
        "vehicle_types": "car,bike,ev",
        "dedicated_bays": "bike,car",
        "profile": "campus",
    },
    {
        "name": "Engineering Block Bay",
        "area": "University Campus",
        "latitude": 12.9825,
        "longitude": 77.5912,
        "total_slots": 100,
        "price_per_hour": 20.0,
        "distance_m": 110.0,
        "vehicle_types": "car,bike",
        "dedicated_bays": "bike",
        "profile": "campus",
    },
    {
        "name": "Library Visitor Parking",
        "area": "University Campus",
        "latitude": 12.9794,
        "longitude": 77.5872,
        "total_slots": 60,
        "price_per_hour": 25.0,
        "distance_m": 320.0,
        "vehicle_types": "car,bike,ev,suv",
        "dedicated_bays": "car,ev",
        "profile": "campus",
    },
    {
        "name": "Hospital Main OPD Lot",
        "area": "General Hospital",
        "latitude": 12.9652,
        "longitude": 77.6020,
        "total_slots": 140,
        "price_per_hour": 30.0,
        "distance_m": 95.0,
        "vehicle_types": "car,bike,ev,suv",
        "dedicated_bays": "car,suv",
        "profile": "hospital",
    },
    {
        "name": "Emergency Wing Annex",
        "area": "General Hospital",
        "latitude": 12.9665,
        "longitude": 77.6038,
        "total_slots": 50,
        "price_per_hour": 50.0,
        "distance_m": 60.0,
        "vehicle_types": "car,suv,ev",
        "dedicated_bays": "car,ev",
        "profile": "hospital",
    },
    {
        "name": "Medical Plaza Parking",
        "area": "General Hospital",
        "latitude": 12.9638,
        "longitude": 77.6001,
        "total_slots": 110,
        "price_per_hour": 20.0,
        "distance_m": 390.0,
        "vehicle_types": "car,bike",
        "dedicated_bays": "car,bike",
        "profile": "hospital",
    },
    {
        "name": "Station Road Complex",
        "area": "Commercial Hub",
        "latitude": 12.9762,
        "longitude": 77.6085,
        "total_slots": 150,
        "price_per_hour": 20.0,
        "distance_m": 400.0,
        "vehicle_types": "car,bike,suv",
        "dedicated_bays": "car,bike",
        "profile": "commercial",
    },
    {
        "name": "Tech Park Tower B",
        "area": "Commercial Hub",
        "latitude": 12.9778,
        "longitude": 77.6104,
        "total_slots": 180,
        "price_per_hour": 45.0,
        "distance_m": 150.0,
        "vehicle_types": "car,bike,ev,suv",
        "dedicated_bays": "car,ev",
        "profile": "commercial",
    },
    {
        "name": "Market Square Lot",
        "area": "Commercial Hub",
        "latitude": 12.9746,
        "longitude": 77.6069,
        "total_slots": 80,
        "price_per_hour": 35.0,
        "distance_m": 270.0,
        "vehicle_types": "car,bike",
        "dedicated_bays": "bike",
        "profile": "commercial",
    },
]


def _base_occupancy_curve(profile: str, hour: int, is_weekend: int) -> float:
    """Return expected occupancy ratio in [0.05, 0.96] by area profile, hour, and weekend."""
    if profile == "mall":
        # Peaks in afternoon/evening, higher on weekends
        evening_bump = np.exp(-0.5 * ((hour - 18.5) / 3.2) ** 2)
        afternoon_bump = np.exp(-0.5 * ((hour - 13.5) / 2.5) ** 2)
        base = 0.16 + 0.45 * evening_bump + 0.25 * afternoon_bump
        if is_weekend:
            base += 0.16
    elif profile == "campus":
        # Peaks weekday 9am-4pm; low on weekends
        day_bump = np.exp(-0.5 * ((hour - 11.5) / 3.0) ** 2)
        base = 0.12 + 0.18 * day_bump if is_weekend else 0.15 + 0.72 * day_bump
    elif profile == "hospital":
        # Steady morning/afternoon demand all week
        opd_bump = np.exp(-0.5 * ((hour - 11.0) / 3.8) ** 2)
        evening_visit = np.exp(-0.5 * ((hour - 17.5) / 2.0) ** 2)
        base = 0.25 + 0.52 * opd_bump + 0.18 * evening_visit
        if is_weekend:
            base -= 0.08
    else:  # commercial
        # Weekday office hours 9am-6pm
        work_bump = np.exp(-0.5 * ((hour - 13.0) / 3.3) ** 2)
        base = 0.18 + 0.28 * work_bump if is_weekend else 0.14 + 0.70 * work_bump

    return float(np.clip(base, 0.05, 0.95))


def _is_peak_hour(profile: str, hour: int, is_weekend: int) -> int:
    if profile == "mall":
        return int((16 <= hour <= 21) or (bool(is_weekend) and 12 <= hour <= 21))
    if profile == "campus":
        return int((not bool(is_weekend)) and (9 <= hour <= 16))
    if profile == "hospital":
        return int(9 <= hour <= 14)
    return int((not bool(is_weekend)) and (9 <= hour <= 18))


def generate_datasets(
    config: AppConfig,
    reference_end: datetime | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generate synthetic parking lot snapshot and historical occupancy DataFrames.

    Args:
        config: Validated application configuration.
        reference_end: Optional end timestamp for the historical window (defaults to a fixed
            deterministic timestamp when None for reproducibility).

    Returns:
        Tuple of ``(parking_df, history_df)``.
    """
    rng = np.random.default_rng(config.data.seed)
    end_dt = reference_end or datetime(2026, 6, 1, 18, 0, 0)
    total_steps = config.data.history_days * 48  # 30-minute intervals
    start_dt = end_dt - timedelta(minutes=30 * (total_steps - 1))

    areas = ["City Center Mall", "University Campus", "General Hospital", "Commercial Hub"]
    profiles = ["mall", "campus", "hospital", "commercial"]

    lots: list[dict[str, Any]] = []
    lot_profiles: dict[int, str] = {}

    for idx in range(config.data.n_lots):
        lot_id = idx + 1
        if idx < len(LOT_CATALOG):
            entry = dict(LOT_CATALOG[idx])
        else:
            area_idx = idx % len(areas)
            entry = {
                "name": f"Overflow Lot {lot_id}",
                "area": areas[area_idx],
                "latitude": 12.9700 + float(rng.uniform(-0.015, 0.015)),
                "longitude": 77.5950 + float(rng.uniform(-0.015, 0.015)),
                "total_slots": int(rng.integers(50, 160)),
                "price_per_hour": float(rng.choice([20, 25, 30, 40, 50])),
                "distance_m": float(rng.integers(100, 600)),
                "vehicle_types": "car,bike,ev",
                "dedicated_bays": "car",
                "profile": profiles[area_idx],
            }
        lot_profiles[lot_id] = str(entry.pop("profile"))
        entry["lot_id"] = lot_id
        entry["is_open"] = 1
        lots.append(entry)

    # Generate historical occupancy at 30-min cadence with AR(1) temporal smoothness
    history_rows: list[dict[str, object]] = []
    latest_occupied: dict[int, int] = {}
    log_id = 1

    for lot in lots:
        lot_id = int(lot["lot_id"])
        capacity = int(lot["total_slots"])
        profile = lot_profiles[lot_id]
        lot_bias = float(rng.normal(0.0, 0.06))
        prev_residual = 0.0

        for step in range(total_steps):
            ts = start_dt + timedelta(minutes=30 * step)
            hour = ts.hour
            minute_bucket = 0 if ts.minute < 30 else 30
            day_of_week = ts.weekday()
            is_weekend = int(day_of_week >= 5)
            is_peak = _is_peak_hour(profile, hour, is_weekend)

            expected = _base_occupancy_curve(profile, hour, is_weekend) + lot_bias
            # AR(1) residual creates realistic temporal continuity for lag/rolling features
            residual = 0.72 * prev_residual + float(rng.normal(0.0, 0.045))
            prev_residual = residual

            occ_rate = float(np.clip(expected + residual, 0.02, 0.99))
            occupied_slots = int(round(occ_rate * capacity))
            occupied_slots = max(0, min(capacity, occupied_slots))
            actual_rate = round(occupied_slots / capacity, 4)

            history_rows.append(
                {
                    "log_id": log_id,
                    "lot_id": lot_id,
                    "timestamp": ts.isoformat(timespec="minutes"),
                    "occupied_slots": occupied_slots,
                    "total_slots": capacity,
                    "occupancy_rate": actual_rate,
                    "hour": hour,
                    "minute_bucket": minute_bucket,
                    "day_of_week": day_of_week,
                    "is_weekend": is_weekend,
                    "is_peak_hour": is_peak,
                }
            )
            log_id += 1
            latest_occupied[lot_id] = occupied_slots

    # Populate current snapshot on parking lots using latest historical step
    for lot in lots:
        lot_id = int(lot["lot_id"])
        capacity = int(lot["total_slots"])
        occupied = latest_occupied[lot_id]
        lot["occupied_slots"] = occupied
        lot["available_slots"] = capacity - occupied

    parking_cols = [
        "lot_id",
        "name",
        "area",
        "latitude",
        "longitude",
        "total_slots",
        "occupied_slots",
        "available_slots",
        "price_per_hour",
        "distance_m",
        "vehicle_types",
        "dedicated_bays",
        "is_open",
    ]
    parking_df = pd.DataFrame(lots)[parking_cols]
    history_df = pd.DataFrame(history_rows)
    return parking_df, history_df


def write_datasets(config: AppConfig) -> tuple[Path, Path]:
    """Generate and persist CSV datasets to the paths specified in config."""
    parking_df, history_df = generate_datasets(config)

    parking_path = config.data.parking_csv_path
    history_path = config.data.history_csv_path
    parking_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.parent.mkdir(parents=True, exist_ok=True)

    parking_df.to_csv(parking_path, index=False)
    history_df.to_csv(history_path, index=False)
    return parking_path, history_path


def main() -> None:
    """CLI entry point to generate synthetic parking datasets."""
    parser = argparse.ArgumentParser(description="Generate synthetic ParkSmart AI datasets.")
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help="Path to settings.yaml configuration file.",
    )
    args = parser.parse_args()
    cfg = load_config(args.config)
    parking_path, history_path = write_datasets(cfg)
    print(f"Generated parking snapshot: {parking_path}")
    print(f"Generated historical occupancy: {history_path}")


if __name__ == "__main__":
    main()
