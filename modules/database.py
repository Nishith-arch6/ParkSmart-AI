"""SQLite repository layer for ParkSmart AI with parameterized queries and transactions."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class ParkingLot:
    """Domain representation of a parking lot."""

    lot_id: int
    name: str
    area: str
    latitude: float
    longitude: float
    total_slots: int
    occupied_slots: int
    price_per_hour: float
    distance_m: float
    vehicle_types: tuple[str, ...]
    dedicated_bays: tuple[str, ...]
    is_open: bool

    @property
    def available_slots(self) -> int:
        """Number of unoccupied parking slots."""
        return max(0, self.total_slots - self.occupied_slots)

    @property
    def occupancy_rate(self) -> float:
        """Fraction of occupied slots in [0.0, 1.0]."""
        if self.total_slots <= 0:
            return 1.0
        return min(1.0, max(0.0, self.occupied_slots / self.total_slots))


@dataclass(frozen=True)
class VehicleSlotBreakdown:
    """Per-vehicle-type capacity and occupancy for a lot."""

    lot_id: int
    vehicle_type: str
    total_slots: int
    occupied_slots: int

    @property
    def available_slots(self) -> int:
        """Unoccupied slots for this vehicle type."""
        return max(0, self.total_slots - self.occupied_slots)


def _parse_csv_tokens(raw: str) -> tuple[str, ...]:
    return tuple(token.strip().lower() for token in raw.split(",") if token.strip())


def _allocate_vehicle_slots(
    total_slots: int, occupied_slots: int, vehicle_types: tuple[str, ...]
) -> list[tuple[str, int, int]]:
    """Split lot-level total and occupied slots proportionally across supported vehicle types."""
    if not vehicle_types:
        vehicle_types = ("car",)

    n = len(vehicle_types)
    base_cap = total_slots // n
    rem_cap = total_slots % n
    caps = [base_cap + (1 if idx < rem_cap else 0) for idx in range(n)]

    ratio = (occupied_slots / total_slots) if total_slots > 0 else 0.0
    occs = [min(cap, int(round(cap * ratio))) for cap in caps]

    # Reconcile rounding difference so sum(occs) == occupied_slots
    diff = occupied_slots - sum(occs)
    idx = 0
    while diff != 0 and n > 0:
        pos = idx % n
        if diff > 0 and occs[pos] < caps[pos]:
            occs[pos] += 1
            diff -= 1
        elif diff < 0 and occs[pos] > 0:
            occs[pos] -= 1
            diff += 1
        idx += 1
        if idx > total_slots + n * 2:
            break

    return [(vtype, caps[i], occs[i]) for i, vtype in enumerate(vehicle_types)]


class ParkingDatabase:
    """Repository managing SQLite storage for lots, occupancy logs, recommendations, and feedback."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize_schema(self) -> None:
        """Create tables and indexes if they do not already exist."""
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS PARKING_LOT (
                    lot_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    area TEXT NOT NULL,
                    latitude REAL NOT NULL,
                    longitude REAL NOT NULL,
                    total_slots INTEGER NOT NULL CHECK (total_slots >= 0),
                    occupied_slots INTEGER NOT NULL CHECK (occupied_slots >= 0),
                    price_per_hour REAL NOT NULL CHECK (price_per_hour >= 0),
                    distance_m REAL NOT NULL CHECK (distance_m >= 0),
                    vehicle_types TEXT NOT NULL,
                    dedicated_bays TEXT NOT NULL DEFAULT '',
                    is_open INTEGER NOT NULL DEFAULT 1 CHECK (is_open IN (0, 1)),
                    CHECK (occupied_slots <= total_slots)
                );

                CREATE TABLE IF NOT EXISTS LOT_VEHICLE_SLOTS (
                    lot_id INTEGER NOT NULL,
                    vehicle_type TEXT NOT NULL,
                    total_slots INTEGER NOT NULL CHECK (total_slots >= 0),
                    occupied_slots INTEGER NOT NULL CHECK (occupied_slots >= 0),
                    PRIMARY KEY (lot_id, vehicle_type),
                    FOREIGN KEY (lot_id) REFERENCES PARKING_LOT(lot_id) ON DELETE CASCADE,
                    CHECK (occupied_slots <= total_slots)
                );

                CREATE TABLE IF NOT EXISTS OCCUPANCY_LOG (
                    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    lot_id INTEGER NOT NULL,
                    timestamp TEXT NOT NULL,
                    occupied_slots INTEGER NOT NULL CHECK (occupied_slots >= 0),
                    occupancy_rate REAL NOT NULL CHECK (occupancy_rate >= 0.0 AND occupancy_rate <= 1.0),
                    FOREIGN KEY (lot_id) REFERENCES PARKING_LOT(lot_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS RECOMMENDATION (
                    rec_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    vehicle_type TEXT NOT NULL,
                    destination_area TEXT NOT NULL DEFAULT 'All Areas',
                    weights_json TEXT NOT NULL,
                    recommended_lot_id INTEGER NOT NULL,
                    score REAL NOT NULL,
                    predicted_demand TEXT NOT NULL,
                    FOREIGN KEY (recommended_lot_id) REFERENCES PARKING_LOT(lot_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS FEEDBACK (
                    feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    rec_id INTEGER NOT NULL UNIQUE,
                    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
                    accepted INTEGER NOT NULL CHECK (accepted IN (0, 1)),
                    comment TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (rec_id) REFERENCES RECOMMENDATION(rec_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_occupancy_lot_ts
                    ON OCCUPANCY_LOG (lot_id, timestamp);
                CREATE INDEX IF NOT EXISTS idx_recommendation_created
                    ON RECOMMENDATION (created_at);
                """)

    @staticmethod
    def _row_to_lot(row: sqlite3.Row) -> ParkingLot:
        return ParkingLot(
            lot_id=int(row["lot_id"]),
            name=str(row["name"]),
            area=str(row["area"]),
            latitude=float(row["latitude"]),
            longitude=float(row["longitude"]),
            total_slots=int(row["total_slots"]),
            occupied_slots=int(row["occupied_slots"]),
            price_per_hour=float(row["price_per_hour"]),
            distance_m=float(row["distance_m"]),
            vehicle_types=_parse_csv_tokens(str(row["vehicle_types"])),
            dedicated_bays=_parse_csv_tokens(str(row["dedicated_bays"])),
            is_open=bool(row["is_open"]),
        )

    def count_lots(self) -> int:
        """Return the number of parking lots in the database."""
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM PARKING_LOT;").fetchone()
            return int(row["cnt"]) if row else 0

    def seed_from_csv(
        self,
        parking_csv_path: str | Path,
        history_csv_path: str | Path | None = None,
        history_tail_per_lot: int = 48,
    ) -> int:
        """Seed parking lots and recent occupancy logs if database is empty.

        Returns:
            Number of lots inserted (0 if database already contained lots).
        """
        if self.count_lots() > 0:
            return 0

        p_path = Path(parking_csv_path)
        if not p_path.exists():
            raise FileNotFoundError(f"Parking snapshot CSV not found: {p_path}")

        lots_df = pd.read_csv(p_path)
        inserted = 0

        with self._connect() as conn:
            for rec in lots_df.to_dict(orient="records"):
                lot_id = int(rec["lot_id"])
                total_slots = int(rec["total_slots"])
                occupied_slots = int(rec["occupied_slots"])
                vtypes = _parse_csv_tokens(str(rec["vehicle_types"]))
                dedicated = str(rec.get("dedicated_bays", ""))

                conn.execute(
                    """
                    INSERT INTO PARKING_LOT (
                        lot_id, name, area, latitude, longitude, total_slots,
                        occupied_slots, price_per_hour, distance_m,
                        vehicle_types, dedicated_bays, is_open
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        lot_id,
                        str(rec["name"]),
                        str(rec["area"]),
                        float(rec["latitude"]),
                        float(rec["longitude"]),
                        total_slots,
                        occupied_slots,
                        float(rec["price_per_hour"]),
                        float(rec["distance_m"]),
                        ",".join(vtypes),
                        dedicated,
                        int(rec.get("is_open", 1)),
                    ),
                )

                for vtype, v_total, v_occ in _allocate_vehicle_slots(
                    total_slots, occupied_slots, vtypes
                ):
                    conn.execute(
                        """
                        INSERT INTO LOT_VEHICLE_SLOTS (lot_id, vehicle_type, total_slots, occupied_slots)
                        VALUES (?, ?, ?, ?);
                        """,
                        (lot_id, vtype, v_total, v_occ),
                    )
                inserted += 1

            if history_csv_path is not None and Path(history_csv_path).exists():
                hist_df = pd.read_csv(history_csv_path)
                if not hist_df.empty:
                    recent_df = (
                        hist_df.sort_values(["lot_id", "timestamp"])
                        .groupby("lot_id", as_index=False)
                        .tail(history_tail_per_lot)
                    )
                    rows = [
                        (
                            int(r["lot_id"]),
                            str(r["timestamp"]),
                            int(r["occupied_slots"]),
                            float(r["occupancy_rate"]),
                        )
                        for r in recent_df.to_dict(orient="records")
                    ]
                    conn.executemany(
                        """
                        INSERT INTO OCCUPANCY_LOG (lot_id, timestamp, occupied_slots, occupancy_rate)
                        VALUES (?, ?, ?, ?);
                        """,
                        rows,
                    )

        return inserted

    def list_lots(self, area: str | None = None, only_open: bool = False) -> list[ParkingLot]:
        """Return all parking lots, optionally filtered by area and open status."""
        clauses: list[str] = []
        params: list[Any] = []
        if area and area != "All Areas":
            clauses.append("area = ?")
            params.append(area)
        if only_open:
            clauses.append("is_open = 1")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM PARKING_LOT {where_sql} ORDER BY lot_id ASC;"

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._row_to_lot(row) for row in rows]

    def list_areas(self) -> list[str]:
        """Return sorted unique destination areas."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT area FROM PARKING_LOT ORDER BY area ASC;"
            ).fetchall()
            return [str(r["area"]) for r in rows]

    def get_lot(self, lot_id: int) -> ParkingLot | None:
        """Fetch a single parking lot by ID."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM PARKING_LOT WHERE lot_id = ?;",
                (lot_id,),
            ).fetchone()
            return self._row_to_lot(row) if row else None

    def get_vehicle_slots(self, lot_id: int) -> list[VehicleSlotBreakdown]:
        """Return per-vehicle-type slot allocations for a lot."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT lot_id, vehicle_type, total_slots, occupied_slots
                FROM LOT_VEHICLE_SLOTS
                WHERE lot_id = ?
                ORDER BY vehicle_type ASC;
                """,
                (lot_id,),
            ).fetchall()
            return [
                VehicleSlotBreakdown(
                    lot_id=int(r["lot_id"]),
                    vehicle_type=str(r["vehicle_type"]),
                    total_slots=int(r["total_slots"]),
                    occupied_slots=int(r["occupied_slots"]),
                )
                for r in rows
            ]

    def get_all_vehicle_slots_map(self) -> dict[int, dict[str, VehicleSlotBreakdown]]:
        """Return mapping of lot_id -> {vehicle_type -> VehicleSlotBreakdown}."""
        with self._connect() as conn:
            rows = conn.execute("""
                SELECT lot_id, vehicle_type, total_slots, occupied_slots
                FROM LOT_VEHICLE_SLOTS
                ORDER BY lot_id ASC, vehicle_type ASC;
                """).fetchall()
        result: dict[int, dict[str, VehicleSlotBreakdown]] = {}
        for r in rows:
            lid = int(r["lot_id"])
            vtype = str(r["vehicle_type"])
            result.setdefault(lid, {})[vtype] = VehicleSlotBreakdown(
                lot_id=lid,
                vehicle_type=vtype,
                total_slots=int(r["total_slots"]),
                occupied_slots=int(r["occupied_slots"]),
            )
        return result

    def create_lot(
        self,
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
        """Insert a new parking lot and initialize its vehicle-type slots."""
        if total_slots < 0 or occupied_slots < 0 or occupied_slots > total_slots:
            raise ValueError(
                f"Invalid slot counts: total_slots={total_slots}, occupied_slots={occupied_slots}"
            )
        if price_per_hour < 0 or distance_m < 0:
            raise ValueError("price_per_hour and distance_m must be non-negative")

        vtypes = tuple(v.strip().lower() for v in vehicle_types if v.strip())
        if not vtypes:
            raise ValueError("At least one vehicle_type is required")
        dbays = tuple(v.strip().lower() for v in dedicated_bays if v.strip())

        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO PARKING_LOT (
                    name, area, latitude, longitude, total_slots, occupied_slots,
                    price_per_hour, distance_m, vehicle_types, dedicated_bays, is_open
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    name.strip(),
                    area.strip(),
                    latitude,
                    longitude,
                    total_slots,
                    occupied_slots,
                    price_per_hour,
                    distance_m,
                    ",".join(vtypes),
                    ",".join(dbays),
                    int(is_open),
                ),
            )
            lot_id = int(cur.lastrowid)  # type: ignore[arg-type]

            for vtype, v_total, v_occ in _allocate_vehicle_slots(
                total_slots, occupied_slots, vtypes
            ):
                conn.execute(
                    """
                    INSERT INTO LOT_VEHICLE_SLOTS (lot_id, vehicle_type, total_slots, occupied_slots)
                    VALUES (?, ?, ?, ?);
                    """,
                    (lot_id, vtype, v_total, v_occ),
                )

            rate = round(occupied_slots / total_slots, 4) if total_slots > 0 else 1.0
            conn.execute(
                """
                INSERT INTO OCCUPANCY_LOG (lot_id, timestamp, occupied_slots, occupancy_rate)
                VALUES (?, ?, ?, ?);
                """,
                (lot_id, datetime.now().isoformat(timespec="seconds"), occupied_slots, rate),
            )

        lot = self.get_lot(lot_id)
        if lot is None:
            raise RuntimeError("Failed to retrieve newly created parking lot")
        return lot

    def update_lot(
        self,
        lot_id: int,
        *,
        name: str | None = None,
        area: str | None = None,
        total_slots: int | None = None,
        occupied_slots: int | None = None,
        price_per_hour: float | None = None,
        distance_m: float | None = None,
        vehicle_types: tuple[str, ...] | list[str] | None = None,
        dedicated_bays: tuple[str, ...] | list[str] | None = None,
        is_open: bool | None = None,
    ) -> ParkingLot:
        """Update parking lot fields transactionally and log occupancy if changed."""
        existing = self.get_lot(lot_id)
        if existing is None:
            raise ValueError(f"Parking lot {lot_id} not found")

        new_total = existing.total_slots if total_slots is None else int(total_slots)
        new_occ = existing.occupied_slots if occupied_slots is None else int(occupied_slots)
        if new_total < 0 or new_occ < 0 or new_occ > new_total:
            raise ValueError(
                f"Invalid slot counts: total_slots={new_total}, occupied_slots={new_occ}"
            )

        new_price = existing.price_per_hour if price_per_hour is None else float(price_per_hour)
        new_dist = existing.distance_m if distance_m is None else float(distance_m)
        if new_price < 0 or new_dist < 0:
            raise ValueError("price_per_hour and distance_m must be non-negative")

        new_vtypes = (
            existing.vehicle_types
            if vehicle_types is None
            else tuple(v.strip().lower() for v in vehicle_types if v.strip())
        )
        if not new_vtypes:
            raise ValueError("vehicle_types cannot be empty")
        new_dbays = (
            existing.dedicated_bays
            if dedicated_bays is None
            else tuple(v.strip().lower() for v in dedicated_bays if v.strip())
        )
        new_open = existing.is_open if is_open is None else bool(is_open)

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE PARKING_LOT
                SET name = ?, area = ?, total_slots = ?, occupied_slots = ?,
                    price_per_hour = ?, distance_m = ?, vehicle_types = ?,
                    dedicated_bays = ?, is_open = ?
                WHERE lot_id = ?;
                """,
                (
                    existing.name if name is None else name.strip(),
                    existing.area if area is None else area.strip(),
                    new_total,
                    new_occ,
                    new_price,
                    new_dist,
                    ",".join(new_vtypes),
                    ",".join(new_dbays),
                    int(new_open),
                    lot_id,
                ),
            )

            # Recompute per-vehicle slot breakdown when totals or vehicle types change
            if (
                new_total != existing.total_slots
                or new_occ != existing.occupied_slots
                or new_vtypes != existing.vehicle_types
            ):
                conn.execute("DELETE FROM LOT_VEHICLE_SLOTS WHERE lot_id = ?;", (lot_id,))
                for vtype, v_total, v_occ in _allocate_vehicle_slots(
                    new_total, new_occ, new_vtypes
                ):
                    conn.execute(
                        """
                        INSERT INTO LOT_VEHICLE_SLOTS (lot_id, vehicle_type, total_slots, occupied_slots)
                        VALUES (?, ?, ?, ?);
                        """,
                        (lot_id, vtype, v_total, v_occ),
                    )

                rate = round(new_occ / new_total, 4) if new_total > 0 else 1.0
                conn.execute(
                    """
                    INSERT INTO OCCUPANCY_LOG (lot_id, timestamp, occupied_slots, occupancy_rate)
                    VALUES (?, ?, ?, ?);
                    """,
                    (lot_id, datetime.now().isoformat(timespec="seconds"), new_occ, rate),
                )

        updated = self.get_lot(lot_id)
        assert updated is not None
        return updated

    def adjust_vehicle_slots(self, lot_id: int, vehicle_type: str, delta: int) -> ParkingLot:
        """Increment or decrement occupied slots for a specific vehicle type transactionally."""
        vtype = vehicle_type.strip().lower()
        with self._connect() as conn:
            lot_row = conn.execute(
                "SELECT * FROM PARKING_LOT WHERE lot_id = ?;", (lot_id,)
            ).fetchone()
            if lot_row is None:
                raise ValueError(f"Parking lot {lot_id} not found")

            v_row = conn.execute(
                """
                SELECT total_slots, occupied_slots FROM LOT_VEHICLE_SLOTS
                WHERE lot_id = ? AND vehicle_type = ?;
                """,
                (lot_id, vtype),
            ).fetchone()

            if v_row is not None:
                v_total = int(v_row["total_slots"])
                v_new_occ = int(v_row["occupied_slots"]) + delta
                if v_new_occ < 0 or v_new_occ > v_total:
                    raise ValueError(
                        f"Cannot adjust {vtype} slots by {delta}: "
                        f"current={v_row['occupied_slots']}, capacity={v_total}"
                    )
                conn.execute(
                    """
                    UPDATE LOT_VEHICLE_SLOTS SET occupied_slots = ?
                    WHERE lot_id = ? AND vehicle_type = ?;
                    """,
                    (v_new_occ, lot_id, vtype),
                )

            lot_total = int(lot_row["total_slots"])
            lot_new_occ = int(lot_row["occupied_slots"]) + delta
            if lot_new_occ < 0 or lot_new_occ > lot_total:
                raise ValueError(
                    f"Cannot adjust lot {lot_id} slots by {delta}: "
                    f"current={lot_row['occupied_slots']}, capacity={lot_total}"
                )
            conn.execute(
                "UPDATE PARKING_LOT SET occupied_slots = ? WHERE lot_id = ?;",
                (lot_new_occ, lot_id),
            )
            rate = round(lot_new_occ / lot_total, 4) if lot_total > 0 else 1.0
            conn.execute(
                """
                INSERT INTO OCCUPANCY_LOG (lot_id, timestamp, occupied_slots, occupancy_rate)
                VALUES (?, ?, ?, ?);
                """,
                (lot_id, datetime.now().isoformat(timespec="seconds"), lot_new_occ, rate),
            )

        updated = self.get_lot(lot_id)
        assert updated is not None
        return updated

    def delete_lot(self, lot_id: int) -> bool:
        """Delete a parking lot by ID. Returns True if a row was deleted."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM PARKING_LOT WHERE lot_id = ?;", (lot_id,))
            return cur.rowcount > 0

    def get_recent_occupancy_logs(self, lot_id: int, limit: int = 12) -> list[dict[str, Any]]:
        """Fetch most recent occupancy log entries for a lot ordered chronologically."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT log_id, lot_id, timestamp, occupied_slots, occupancy_rate
                FROM OCCUPANCY_LOG
                WHERE lot_id = ?
                ORDER BY timestamp DESC, log_id DESC
                LIMIT ?;
                """,
                (lot_id, limit),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def record_recommendation(
        self,
        *,
        vehicle_type: str,
        destination_area: str,
        weights: dict[str, float],
        recommended_lot_id: int,
        score: float,
        predicted_demand: str,
    ) -> int:
        """Persist a recommendation decision and return its rec_id."""
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO RECOMMENDATION (
                    created_at, vehicle_type, destination_area, weights_json,
                    recommended_lot_id, score, predicted_demand
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    datetime.now().isoformat(timespec="seconds"),
                    vehicle_type.strip().lower(),
                    destination_area,
                    json.dumps(weights, sort_keys=True),
                    recommended_lot_id,
                    float(score),
                    predicted_demand,
                ),
            )
            return int(cur.lastrowid)  # type: ignore[arg-type]

    def record_feedback(
        self,
        *,
        rec_id: int,
        rating: int,
        accepted: bool,
        comment: str = "",
    ) -> int:
        """Persist or update user feedback for a recommendation."""
        if not 1 <= rating <= 5:
            raise ValueError(f"rating must be between 1 and 5, got {rating}")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO FEEDBACK (rec_id, rating, accepted, comment, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(rec_id) DO UPDATE SET
                    rating = excluded.rating,
                    accepted = excluded.accepted,
                    comment = excluded.comment,
                    created_at = excluded.created_at;
                """,
                (
                    rec_id,
                    int(rating),
                    int(accepted),
                    comment.strip(),
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            row = conn.execute(
                "SELECT feedback_id FROM FEEDBACK WHERE rec_id = ?;",
                (rec_id,),
            ).fetchone()
            return int(row["feedback_id"]) if row else 0

    def get_recommendation_history(self, limit: int = 100) -> pd.DataFrame:
        """Return joined recommendation + lot + feedback history as a DataFrame."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    r.rec_id,
                    r.created_at,
                    r.vehicle_type,
                    r.destination_area,
                    p.name AS lot_name,
                    p.area AS lot_area,
                    r.score,
                    r.predicted_demand,
                    r.weights_json,
                    f.rating,
                    f.accepted,
                    f.comment
                FROM RECOMMENDATION r
                JOIN PARKING_LOT p ON r.recommended_lot_id = p.lot_id
                LEFT JOIN FEEDBACK f ON r.rec_id = f.rec_id
                ORDER BY r.rec_id DESC
                LIMIT ?;
                """,
                (limit,),
            ).fetchall()
        if not rows:
            return pd.DataFrame(
                columns=[
                    "rec_id",
                    "created_at",
                    "vehicle_type",
                    "destination_area",
                    "lot_name",
                    "lot_area",
                    "score",
                    "predicted_demand",
                    "weights_json",
                    "rating",
                    "accepted",
                    "comment",
                ]
            )
        return pd.DataFrame([dict(r) for r in rows])

    def get_feedback_lot_adjustments(self) -> dict[int, float]:
        """Compute small bounded utility adjustments per lot from historical user ratings.

        Maps average rating in [1, 5] to an adjustment in [-0.03, +0.03] when at least one
        feedback record exists for that lot, enabling the agent's feedback loop.
        """
        with self._connect() as conn:
            rows = conn.execute("""
                SELECT r.recommended_lot_id AS lot_id, AVG(f.rating) AS avg_rating, COUNT(*) AS cnt
                FROM FEEDBACK f
                JOIN RECOMMENDATION r ON f.rec_id = r.rec_id
                GROUP BY r.recommended_lot_id;
                """).fetchall()
        adjustments: dict[int, float] = {}
        for row in rows:
            avg_rating = float(row["avg_rating"])
            # Centered at 3.0 -> [-0.03, +0.03]
            adjustments[int(row["lot_id"])] = round(((avg_rating - 3.0) / 2.0) * 0.03, 4)
        return adjustments
