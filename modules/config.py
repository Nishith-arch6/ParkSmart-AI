"""Configuration loader and validator for ParkSmart AI."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

WEIGHT_KEYS: tuple[str, ...] = (
    "distance",
    "price",
    "availability",
    "vehicle_match",
    "demand_risk",
)

DEFAULT_CONFIG_PATH = Path("config/settings.yaml")


@dataclass(frozen=True)
class ScoringConfig:
    """Scoring weights and ranking settings."""

    weights: dict[str, float]
    top_k: int


@dataclass(frozen=True)
class ConstraintsConfig:
    """Default hard-constraint ceilings."""

    max_distance_m: float
    max_price_per_hour: float


@dataclass(frozen=True)
class DemandThresholds:
    """Occupancy rate thresholds separating Low / Medium / High classes."""

    low_max: float
    medium_max: float


@dataclass(frozen=True)
class DemandConfig:
    """Demand prediction engine settings."""

    thresholds: DemandThresholds
    model_path: Path
    meta_path: Path


@dataclass(frozen=True)
class DataConfig:
    """Synthetic dataset generation settings."""

    seed: int
    n_lots: int
    history_days: int
    parking_csv_path: Path
    history_csv_path: Path


@dataclass(frozen=True)
class DatabaseConfig:
    """SQLite database path settings."""

    path: Path


@dataclass(frozen=True)
class AppConfig:
    """Top-level validated application configuration."""

    scoring: ScoringConfig
    constraints: ConstraintsConfig
    demand: DemandConfig
    data: DataConfig
    database: DatabaseConfig
    base_dir: Path


def validate_weights(weights: Mapping[str, float], tolerance: float = 1e-6) -> dict[str, float]:
    """Validate that scoring weights contain all required keys, are non-negative, and sum to 1.

    Args:
        weights: Mapping of criterion names to numeric weights.
        tolerance: Allowed floating-point deviation from 1.0.

    Returns:
        Normalized float dictionary containing the validated weights.

    Raises:
        ValueError: If keys are missing/unknown, any weight is negative, or weights do not sum to 1.
    """
    missing = [key for key in WEIGHT_KEYS if key not in weights]
    if missing:
        raise ValueError(f"Missing required scoring weight(s): {', '.join(missing)}")

    extra = [key for key in weights if key not in WEIGHT_KEYS]
    if extra:
        raise ValueError(f"Unknown scoring weight(s): {', '.join(extra)}")

    cleaned: dict[str, float] = {}
    for key in WEIGHT_KEYS:
        value = float(weights[key])
        if value < 0.0:
            raise ValueError(f"Weight '{key}' must be non-negative, got {value}")
        cleaned[key] = value

    total = sum(cleaned.values())
    if abs(total - 1.0) > tolerance:
        raise ValueError(f"Scoring weights must sum to 1.0 (within {tolerance}), got {total:.6f}")

    return cleaned


def _resolve_path(raw_path: str | Path, base_dir: Path) -> Path:
    path = Path(raw_path)
    return path if path.is_absolute() else (base_dir / path)


def load_config(config_path: str | Path = DEFAULT_CONFIG_PATH) -> AppConfig:
    """Load and validate configuration from a YAML file.

    Args:
        config_path: Path to the YAML settings file.

    Returns:
        Validated ``AppConfig`` instance.

    Raises:
        FileNotFoundError: If ``config_path`` does not exist.
        ValueError: If any configuration section or value is invalid.
    """
    path = Path(config_path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")

    with path.open("r", encoding="utf-8") as fh:
        raw: dict[str, Any] = yaml.safe_load(fh) or {}

    # Resolve project root as parent of 'config/' if config resides inside config/, else parent dir
    base_dir = path.parent.parent if path.parent.name == "config" else path.parent

    try:
        scoring_raw = raw["scoring"]
        weights = validate_weights(scoring_raw["weights"])
        top_k = int(scoring_raw.get("top_k", 5))
        if top_k < 1:
            raise ValueError(f"scoring.top_k must be >= 1, got {top_k}")

        constraints_raw = raw["constraints"]
        max_distance_m = float(constraints_raw["max_distance_m"])
        max_price_per_hour = float(constraints_raw["max_price_per_hour"])
        if max_distance_m <= 0:
            raise ValueError(f"constraints.max_distance_m must be > 0, got {max_distance_m}")
        if max_price_per_hour < 0:
            raise ValueError(
                f"constraints.max_price_per_hour must be >= 0, got {max_price_per_hour}"
            )

        demand_raw = raw["demand"]
        thresh_raw = demand_raw["thresholds"]
        low_max = float(thresh_raw["low_max"])
        medium_max = float(thresh_raw["medium_max"])
        if not (0.0 < low_max < medium_max < 1.0):
            raise ValueError(
                f"Demand thresholds must satisfy 0 < low_max < medium_max < 1, "
                f"got low_max={low_max}, medium_max={medium_max}"
            )

        data_raw = raw["data"]
        seed = int(data_raw["seed"])
        n_lots = int(data_raw["n_lots"])
        history_days = int(data_raw["history_days"])
        if n_lots < 1 or history_days < 1:
            raise ValueError("data.n_lots and data.history_days must both be >= 1")

        db_raw = raw["database"]
    except KeyError as exc:
        raise ValueError(f"Missing required configuration key: {exc}") from exc

    return AppConfig(
        scoring=ScoringConfig(weights=weights, top_k=top_k),
        constraints=ConstraintsConfig(
            max_distance_m=max_distance_m,
            max_price_per_hour=max_price_per_hour,
        ),
        demand=DemandConfig(
            thresholds=DemandThresholds(low_max=low_max, medium_max=medium_max),
            model_path=_resolve_path(demand_raw["model_path"], base_dir),
            meta_path=_resolve_path(
                demand_raw.get("meta_path", "models/demand_model_meta.json"), base_dir
            ),
        ),
        data=DataConfig(
            seed=seed,
            n_lots=n_lots,
            history_days=history_days,
            parking_csv_path=_resolve_path(
                data_raw.get("parking_csv_path", "data/parking_data.csv"), base_dir
            ),
            history_csv_path=_resolve_path(
                data_raw.get("history_csv_path", "data/historical_occupancy.csv"), base_dir
            ),
        ),
        database=DatabaseConfig(path=_resolve_path(db_raw["path"], base_dir)),
        base_dir=base_dir,
    )
