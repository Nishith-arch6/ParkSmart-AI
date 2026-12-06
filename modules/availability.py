"""Availability management and change-notification layer for ParkSmart AI."""

from __future__ import annotations

import random
from collections.abc import Callable
from typing import Any

from modules.database import ParkingDatabase, ParkingLot, VehicleSlotBreakdown

ChangeCallback = Callable[[int | None], None]


class AvailabilityManager:
    """Manages parking lot capacities, slot updates, and availability change notifications."""

    def __init__(self, db: ParkingDatabase) -> None:
        self.db = db
        self._listeners: list[ChangeCallback] = []

    def register_listener(self, callback: ChangeCallback) -> None:
        """Register a callback invoked whenever lot availability changes."""
        if callback not in self._listeners:
            self._listeners.append(callback)

    def _notify(self, lot_id: int | None) -> None:
        for callback in list(self._listeners):
            callback(lot_id)

    def get_all_lots(self, area: str | None = None, only_open: bool = False) -> list[ParkingLot]:
        """Return parking lots, optionally filtered by area and open status."""
        return self.db.list_lots(area=area, only_open=only_open)

    def get_areas(self) -> list[str]:
        """Return sorted destination areas present in the database."""
        return self.db.list_areas()

    def get_lot(self, lot_id: int) -> ParkingLot | None:
        """Return a single parking lot by ID."""
        return self.db.get_lot(lot_id)

    def get_vehicle_slots(self, lot_id: int) -> list[VehicleSlotBreakdown]:
        """Return per-vehicle slot breakdown for a lot."""
        return self.db.get_vehicle_slots(lot_id)

    def get_all_vehicle_slots_map(self) -> dict[int, dict[str, VehicleSlotBreakdown]]:
        """Return nested map of lot_id -> vehicle_type -> VehicleSlotBreakdown."""
        return self.db.get_all_vehicle_slots_map()

    def update_occupancy(self, lot_id: int, occupied_slots: int) -> ParkingLot:
        """Set occupied slot count for a lot and notify listeners."""
        updated = self.db.update_lot(lot_id, occupied_slots=occupied_slots)
        self._notify(lot_id)
        return updated

    def occupy_slot(self, lot_id: int, vehicle_type: str, count: int = 1) -> ParkingLot:
        """Reserve/occupy ``count`` slots for a vehicle type in a lot."""
        if count < 1:
            raise ValueError(f"count must be >= 1, got {count}")
        updated = self.db.adjust_vehicle_slots(lot_id, vehicle_type, delta=count)
        self._notify(lot_id)
        return updated

    def release_slot(self, lot_id: int, vehicle_type: str, count: int = 1) -> ParkingLot:
        """Release ``count`` occupied slots for a vehicle type in a lot."""
        if count < 1:
            raise ValueError(f"count must be >= 1, got {count}")
        updated = self.db.adjust_vehicle_slots(lot_id, vehicle_type, delta=-count)
        self._notify(lot_id)
        return updated

    def set_open_status(self, lot_id: int, is_open: bool) -> ParkingLot:
        """Open or close a parking lot and trigger re-planning."""
        updated = self.db.update_lot(lot_id, is_open=is_open)
        self._notify(lot_id)
        return updated

    def add_lot(
        self,
        *,
        name: str,
        area: str,
        latitude: float,
        longitude: float,
        total_slots: int,
        occupied_slots: int,
        price_per_hour: float,
        distance_m: float,
        vehicle_types: tuple[str, ...] | list[str],
        dedicated_bays: tuple[str, ...] | list[str] = (),
        is_open: bool = True,
    ) -> ParkingLot:
        """Create a new parking lot and notify listeners."""
        lot = self.db.create_lot(
            name=name,
            area=area,
            latitude=latitude,
            longitude=longitude,
            total_slots=total_slots,
            occupied_slots=occupied_slots,
            price_per_hour=price_per_hour,
            distance_m=distance_m,
            vehicle_types=vehicle_types,
            dedicated_bays=dedicated_bays,
            is_open=is_open,
        )
        self._notify(lot.lot_id)
        return lot

    def edit_lot(self, lot_id: int, **updates: Any) -> ParkingLot:
        """Update lot properties and notify listeners."""
        updated = self.db.update_lot(lot_id, **updates)
        self._notify(lot_id)
        return updated

    def remove_lot(self, lot_id: int) -> bool:
        """Delete a parking lot and notify listeners."""
        deleted = self.db.delete_lot(lot_id)
        if deleted:
            self._notify(lot_id)
        return deleted

    def simulate_occupancy_shift(
        self, target_lot_id: int | None = None, seed: int | None = None
    ) -> ParkingLot | None:
        """Simulate a dynamic availability change (e.g. a sudden fill-up or departure)."""
        lots = self.get_all_lots()
        if not lots:
            return None

        rng = random.Random(seed)
        lot = self.get_lot(target_lot_id) if target_lot_id is not None else rng.choice(lots)
        if lot is None:
            return None

        if lot.available_slots > 0:
            # Push toward full or high occupancy to demonstrate re-planning
            delta = max(1, int(round(lot.total_slots * 0.25)))
            new_occ = min(lot.total_slots, lot.occupied_slots + delta)
        else:
            # Free up 25% of capacity
            delta = max(1, int(round(lot.total_slots * 0.25)))
            new_occ = max(0, lot.occupied_slots - delta)

        return self.update_occupancy(lot.lot_id, new_occ)
