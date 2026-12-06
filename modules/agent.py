"""Intelligent Parking Agent orchestrating perceive -> reason -> decide -> act -> feedback."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from modules.alternative import AlternativePlanner, ReplanResult
from modules.availability import AvailabilityManager
from modules.config import DEFAULT_CONFIG_PATH, AppConfig, load_config, validate_weights
from modules.database import ParkingDatabase, ParkingLot, VehicleSlotBreakdown
from modules.prediction import DemandPrediction, DemandPredictor
from modules.recommendation import RecommendationEngine, ScoredLot

WEIGHT_PRESETS: dict[str, dict[str, float]] = {
    "Balanced": {
        "distance": 0.30,
        "price": 0.25,
        "availability": 0.20,
        "vehicle_match": 0.15,
        "demand_risk": 0.10,
    },
    "Closest": {
        "distance": 0.55,
        "price": 0.15,
        "availability": 0.15,
        "vehicle_match": 0.10,
        "demand_risk": 0.05,
    },
    "Cheapest": {
        "distance": 0.15,
        "price": 0.55,
        "availability": 0.15,
        "vehicle_match": 0.10,
        "demand_risk": 0.05,
    },
    "Low Demand / Safe": {
        "distance": 0.20,
        "price": 0.15,
        "availability": 0.30,
        "vehicle_match": 0.10,
        "demand_risk": 0.25,
    },
}


@dataclass(frozen=True)
class AgentPerception:
    """Snapshot of environment state and user preferences collected during Perception."""

    lots: list[ParkingLot]
    vehicle_slots_map: dict[int, dict[str, VehicleSlotBreakdown]]
    recent_rates_by_lot: dict[int, list[float]]
    feedback_adjustments: dict[int, float]
    vehicle_type: str
    area: str
    max_distance: float
    max_price: float
    weights: dict[str, float]
    target_time: datetime


@dataclass(frozen=True)
class AgentResult:
    """Complete output of the ParkingAgent decision cycle."""

    rec_id: int | None
    best: ScoredLot | None
    alternatives: list[ScoredLot]
    ranked: list[ScoredLot]
    used_fallback_model: bool
    replan_notice: str
    from_cache: bool
    weights: dict[str, float]


class ParkingAgent:
    """Utility-based intelligent agent for parking recommendation and real-time re-planning."""

    def __init__(
        self,
        *,
        config: AppConfig,
        db: ParkingDatabase,
        availability: AvailabilityManager,
        predictor: DemandPredictor,
        recommender: RecommendationEngine | None = None,
        planner: AlternativePlanner | None = None,
    ) -> None:
        self.config = config
        self.db = db
        self.availability = availability
        self.predictor = predictor
        self.recommender = recommender or RecommendationEngine()
        self.planner = planner or AlternativePlanner()
        self._cache: dict[str, AgentResult] = {}
        self.availability.register_listener(self._on_availability_changed)

    @classmethod
    def from_config(
        cls, config_path: str | Path = DEFAULT_CONFIG_PATH, auto_seed: bool = True
    ) -> ParkingAgent:
        """Construct a fully wired ``ParkingAgent`` from a YAML configuration file."""
        cfg = load_config(config_path)
        db = ParkingDatabase(cfg.database.path)
        if auto_seed and db.count_lots() == 0 and cfg.data.parking_csv_path.exists():
            db.seed_from_csv(cfg.data.parking_csv_path, cfg.data.history_csv_path)

        availability = AvailabilityManager(db)
        predictor = DemandPredictor(
            model_path=cfg.demand.model_path,
            thresholds=cfg.demand.thresholds,
            meta_path=cfg.demand.meta_path,
        )
        return cls(
            config=cfg,
            db=db,
            availability=availability,
            predictor=predictor,
        )

    def _on_availability_changed(self, _lot_id: int | None) -> None:
        """Invalidate cached recommendations whenever environment state changes."""
        self._cache.clear()

    def invalidate_cache(self) -> None:
        """Manually clear the agent's cached recommendation results."""
        self._cache.clear()

    def perceive(
        self,
        *,
        vehicle_type: str = "car",
        area: str = "All Areas",
        max_distance: float | None = None,
        max_price: float | None = None,
        weights: Mapping[str, float] | None = None,
        target_time: datetime | None = None,
    ) -> AgentPerception:
        """Step 1 (Perception): Collect user preferences and current lot/history state."""
        resolved_weights = validate_weights(weights or self.config.scoring.weights)
        lots = self.availability.get_all_lots()
        vslots_map = self.availability.get_all_vehicle_slots_map()
        recent_rates: dict[int, list[float]] = {}
        for lot in lots:
            logs = self.db.get_recent_occupancy_logs(lot.lot_id, limit=12)
            recent_rates[lot.lot_id] = [float(entry["occupancy_rate"]) for entry in logs]

        fb_adj = self.db.get_feedback_lot_adjustments()
        return AgentPerception(
            lots=lots,
            vehicle_slots_map=vslots_map,
            recent_rates_by_lot=recent_rates,
            feedback_adjustments=fb_adj,
            vehicle_type=vehicle_type.strip().lower(),
            area=area,
            max_distance=(
                self.config.constraints.max_distance_m
                if max_distance is None
                else float(max_distance)
            ),
            max_price=(
                self.config.constraints.max_price_per_hour
                if max_price is None
                else float(max_price)
            ),
            weights=resolved_weights,
            target_time=target_time or datetime.now(),
        )

    def reason(self, perception: AgentPerception) -> dict[int, DemandPrediction]:
        """Step 2 (Reasoning): Predict demand risk for each parking lot."""
        demand_by_lot: dict[int, DemandPrediction] = {}
        for lot in perception.lots:
            demand_by_lot[lot.lot_id] = self.predictor.predict(
                lot,
                recent_rates=perception.recent_rates_by_lot.get(lot.lot_id),
                target_time=perception.target_time,
            )
        return demand_by_lot

    def decide(
        self,
        perception: AgentPerception,
        demand_by_lot: dict[int, DemandPrediction],
        *,
        top_k: int | None = None,
        active_lot_id: int | None = None,
    ) -> tuple[list[ScoredLot], ReplanResult]:
        """Step 3 (Decision Making): Filter, score, rank, and evaluate fallback promotion."""
        ranked = self.recommender.rank_lots(
            perception.lots,
            vehicle_type=perception.vehicle_type,
            weights=perception.weights,
            demand_by_lot=demand_by_lot,
            max_distance_m=perception.max_distance,
            max_price_per_hour=perception.max_price,
            top_k=top_k or self.config.scoring.top_k,
            area=perception.area,
            vehicle_slots_map=perception.vehicle_slots_map,
            feedback_adjustments=perception.feedback_adjustments,
        )
        replan = self.planner.handle_selection_change(active_lot_id, ranked)
        return ranked, replan

    def recommend(
        self,
        *,
        vehicle_type: str = "car",
        area: str = "All Areas",
        max_distance: float | None = None,
        max_price: float | None = None,
        weights: Mapping[str, float] | None = None,
        top_k: int | None = None,
        active_lot_id: int | None = None,
        persist: bool = True,
        target_time: datetime | None = None,
    ) -> AgentResult:
        """Run the full Perceive -> Reason -> Decide -> Act pipeline."""
        resolved_weights = validate_weights(weights or self.config.scoring.weights)
        eff_dist = (
            self.config.constraints.max_distance_m if max_distance is None else float(max_distance)
        )
        eff_price = (
            self.config.constraints.max_price_per_hour if max_price is None else float(max_price)
        )
        eff_k = top_k or self.config.scoring.top_k

        cache_key = json.dumps(
            {
                "vehicle_type": vehicle_type.strip().lower(),
                "area": area,
                "max_distance": eff_dist,
                "max_price": eff_price,
                "weights": resolved_weights,
                "top_k": eff_k,
                "active_lot_id": active_lot_id,
                "hour_bucket": (target_time or datetime.now()).strftime("%Y-%m-%d %H:%M")[:15],
            },
            sort_keys=True,
        )

        if cache_key in self._cache and not persist:
            cached = self._cache[cache_key]
            return AgentResult(
                rec_id=cached.rec_id,
                best=cached.best,
                alternatives=cached.alternatives,
                ranked=cached.ranked,
                used_fallback_model=cached.used_fallback_model,
                replan_notice=cached.replan_notice,
                from_cache=True,
                weights=cached.weights,
            )

        perception = self.perceive(
            vehicle_type=vehicle_type,
            area=area,
            max_distance=eff_dist,
            max_price=eff_price,
            weights=resolved_weights,
            target_time=target_time,
        )
        demand_by_lot = self.reason(perception)
        ranked, replan = self.decide(
            perception,
            demand_by_lot,
            top_k=eff_k,
            active_lot_id=active_lot_id,
        )

        best = ranked[0] if ranked else None
        alternatives = ranked[1:] if len(ranked) > 1 else []
        used_fallback = (
            best.demand.used_fallback if best is not None else self.predictor.using_fallback
        )

        rec_id: int | None = None
        if persist and best is not None:
            rec_id = self.db.record_recommendation(
                vehicle_type=perception.vehicle_type,
                destination_area=perception.area,
                weights=resolved_weights,
                recommended_lot_id=best.lot.lot_id,
                score=best.score,
                predicted_demand=best.demand.level,
            )

        result = AgentResult(
            rec_id=rec_id,
            best=best,
            alternatives=alternatives,
            ranked=ranked,
            used_fallback_model=used_fallback,
            replan_notice=replan.message,
            from_cache=False,
            weights=resolved_weights,
        )
        self._cache[cache_key] = result
        return result

    def submit_feedback(
        self,
        *,
        rec_id: int,
        rating: int,
        accepted: bool,
        comment: str = "",
    ) -> int:
        """Step 5 (Feedback): Record user rating/outcome and refresh cached rankings."""
        fb_id = self.db.record_feedback(
            rec_id=rec_id,
            rating=rating,
            accepted=accepted,
            comment=comment,
        )
        self.invalidate_cache()
        return fb_id
