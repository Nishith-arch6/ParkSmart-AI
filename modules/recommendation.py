"""Multi-criteria filtering, normalization, and weighted utility scoring engine."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from modules.config import validate_weights
from modules.database import ParkingLot, VehicleSlotBreakdown
from modules.prediction import DemandPrediction

VALID_VEHICLE_TYPES: frozenset[str] = frozenset({"car", "bike", "ev", "suv"})


@dataclass(frozen=True)
class ScoreBreakdown:
    """Per-criterion weighted contributions to the final utility score."""

    distance: float
    price: float
    availability: float
    vehicle_match: float
    demand_risk: float
    feedback_bonus: float

    def explanation_line(self, total_score: float) -> str:
        """Format a human-readable explanation of how each criterion contributed."""
        parts = [
            f"distance +{self.distance:.2f}",
            f"price +{self.price:.2f}",
            f"availability +{self.availability:.2f}",
            f"vehicle +{self.vehicle_match:.2f}",
            f"demand +{self.demand_risk:.2f}",
        ]
        if self.feedback_bonus != 0.0:
            sign = "+" if self.feedback_bonus >= 0 else ""
            parts.append(f"feedback {sign}{self.feedback_bonus:.2f}")
        return f"{' | '.join(parts)} -> {total_score:.2f}"


@dataclass(frozen=True)
class ScoredLot:
    """Ranked parking lot with total utility score, criterion breakdown, and demand forecast."""

    rank: int
    lot: ParkingLot
    available_for_vehicle: int
    score: float
    breakdown: ScoreBreakdown
    demand: DemandPrediction


def _min_max_normalize(value: float, vmin: float, vmax: float) -> float:
    """Normalize value to [0, 1], returning 0.0 safely when range is zero."""
    if vmax <= vmin:
        return 0.0
    return (value - vmin) / (vmax - vmin)


class RecommendationEngine:
    """Filters feasible lots and ranks them using the utility function U(lot)."""

    def filter_feasible(
        self,
        lots: list[ParkingLot],
        *,
        vehicle_type: str,
        max_distance_m: float,
        max_price_per_hour: float,
        area: str | None = None,
        vehicle_slots_map: dict[int, dict[str, VehicleSlotBreakdown]] | None = None,
    ) -> list[tuple[ParkingLot, int]]:
        """Apply hard constraints and return feasible ``(lot, available_for_vehicle)`` pairs."""
        vtype = vehicle_type.strip().lower()
        if vtype not in VALID_VEHICLE_TYPES:
            raise ValueError(
                f"Unsupported vehicle_type '{vehicle_type}'. "
                f"Expected one of: {', '.join(sorted(VALID_VEHICLE_TYPES))}"
            )

        feasible: list[tuple[ParkingLot, int]] = []
        for lot in lots:
            if area and area != "All Areas" and lot.area != area:
                continue
            if not lot.is_open:
                continue
            if lot.available_slots <= 0:
                continue
            if vtype not in lot.vehicle_types:
                continue
            if lot.distance_m > max_distance_m:
                continue
            if lot.price_per_hour > max_price_per_hour:
                continue

            v_avail = lot.available_slots
            if vehicle_slots_map and lot.lot_id in vehicle_slots_map:
                v_breakdown = vehicle_slots_map[lot.lot_id].get(vtype)
                if v_breakdown is not None:
                    v_avail = v_breakdown.available_slots
                    if v_avail <= 0:
                        continue

            feasible.append((lot, v_avail))
        return feasible

    def rank_lots(
        self,
        lots: list[ParkingLot],
        *,
        vehicle_type: str,
        weights: Mapping[str, float],
        demand_by_lot: Mapping[int, DemandPrediction],
        max_distance_m: float,
        max_price_per_hour: float,
        top_k: int = 5,
        area: str | None = None,
        vehicle_slots_map: dict[int, dict[str, VehicleSlotBreakdown]] | None = None,
        feedback_adjustments: Mapping[int, float] | None = None,
    ) -> list[ScoredLot]:
        """Filter, normalize, score, and return Top-K ranked ``ScoredLot`` candidates."""
        validated_weights = validate_weights(weights)
        vtype = vehicle_type.strip().lower()

        feasible = self.filter_feasible(
            lots,
            vehicle_type=vtype,
            max_distance_m=max_distance_m,
            max_price_per_hour=max_price_per_hour,
            area=area,
            vehicle_slots_map=vehicle_slots_map,
        )
        if not feasible:
            return []

        distances = [lot.distance_m for lot, _ in feasible]
        prices = [lot.price_per_hour for lot, _ in feasible]
        d_min, d_max = min(distances), max(distances)
        p_min, p_max = min(prices), max(prices)

        scored_entries: list[tuple[ParkingLot, int, float, ScoreBreakdown, DemandPrediction]] = []
        for lot, v_avail in feasible:
            d_norm = _min_max_normalize(lot.distance_m, d_min, d_max)
            p_norm = _min_max_normalize(lot.price_per_hour, p_min, p_max)
            a_norm = (lot.available_slots / lot.total_slots) if lot.total_slots > 0 else 0.0
            v_match = 1.0 if vtype in lot.dedicated_bays else 0.6

            demand = demand_by_lot[lot.lot_id]
            h_risk = min(1.0, max(0.0, demand.demand_risk))

            c_dist = validated_weights["distance"] * (1.0 - d_norm)
            c_price = validated_weights["price"] * (1.0 - p_norm)
            c_avail = validated_weights["availability"] * a_norm
            c_veh = validated_weights["vehicle_match"] * v_match
            c_demand = validated_weights["demand_risk"] * (1.0 - h_risk)
            fb_bonus = float((feedback_adjustments or {}).get(lot.lot_id, 0.0))

            raw_score = c_dist + c_price + c_avail + c_veh + c_demand + fb_bonus
            total_score = round(min(1.0, max(0.0, raw_score)), 4)

            breakdown = ScoreBreakdown(
                distance=round(c_dist, 4),
                price=round(c_price, 4),
                availability=round(c_avail, 4),
                vehicle_match=round(c_veh, 4),
                demand_risk=round(c_demand, 4),
                feedback_bonus=round(fb_bonus, 4),
            )
            scored_entries.append((lot, v_avail, total_score, breakdown, demand))

        # Deterministic sort: highest score first, then closer, cheaper, lower lot_id
        scored_entries.sort(
            key=lambda item: (
                -item[2],
                item[0].distance_m,
                item[0].price_per_hour,
                item[0].lot_id,
            )
        )

        limited = scored_entries[: max(1, top_k)]
        return [
            ScoredLot(
                rank=idx + 1,
                lot=lot,
                available_for_vehicle=v_avail,
                score=score,
                breakdown=breakdown,
                demand=demand,
            )
            for idx, (lot, v_avail, score, breakdown, demand) in enumerate(limited)
        ]
