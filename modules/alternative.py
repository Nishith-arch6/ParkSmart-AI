"""Alternative parking planner and automatic fallback re-ranking."""

from __future__ import annotations

from dataclasses import dataclass

from modules.recommendation import ScoredLot


@dataclass(frozen=True)
class ReplanResult:
    """Outcome of checking a previously selected lot against current ranked candidates."""

    previous_lot_id: int | None
    selection_lost: bool
    promoted_lot: ScoredLot | None
    alternatives: list[ScoredLot]
    message: str


class AlternativePlanner:
    """Provides ordered fallback lots and promotes alternatives when a selection becomes unavailable."""

    @staticmethod
    def get_alternatives(
        ranked_lots: list[ScoredLot],
        exclude_lot_id: int | None = None,
    ) -> list[ScoredLot]:
        """Return ordered fallback lots, excluding ``exclude_lot_id`` if specified."""
        if not ranked_lots:
            return []
        if exclude_lot_id is None:
            return ranked_lots[1:]
        return [item for item in ranked_lots if item.lot.lot_id != exclude_lot_id]

    @staticmethod
    def handle_selection_change(
        selected_lot_id: int | None,
        ranked_lots: list[ScoredLot],
    ) -> ReplanResult:
        """Check whether a selected lot remains feasible and promote top alternative if not."""
        if selected_lot_id is None:
            best = ranked_lots[0] if ranked_lots else None
            alts = ranked_lots[1:] if len(ranked_lots) > 1 else []
            return ReplanResult(
                previous_lot_id=None,
                selection_lost=False,
                promoted_lot=best,
                alternatives=alts,
                message="",
            )

        still_valid = any(item.lot.lot_id == selected_lot_id for item in ranked_lots)
        if still_valid:
            alts = [item for item in ranked_lots if item.lot.lot_id != selected_lot_id]
            current = next(item for item in ranked_lots if item.lot.lot_id == selected_lot_id)
            return ReplanResult(
                previous_lot_id=selected_lot_id,
                selection_lost=False,
                promoted_lot=current,
                alternatives=alts,
                message="",
            )

        if not ranked_lots:
            return ReplanResult(
                previous_lot_id=selected_lot_id,
                selection_lost=True,
                promoted_lot=None,
                alternatives=[],
                message=(
                    f"Selected lot #{selected_lot_id} became unavailable, "
                    "and no alternative lots currently satisfy your constraints."
                ),
            )

        promoted = ranked_lots[0]
        alts = ranked_lots[1:]
        return ReplanResult(
            previous_lot_id=selected_lot_id,
            selection_lost=True,
            promoted_lot=promoted,
            alternatives=alts,
            message=(
                f"Previously selected lot #{selected_lot_id} is now unavailable. "
                f"Automatically promoted {promoted.lot.name} (score {promoted.score:.2f})."
            ),
        )
