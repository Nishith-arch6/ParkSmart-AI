"""SQLAlchemy ORM models and analytics queries over the existing ParkSmart SQLite schema."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import (
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    create_engine,
    func,
    select,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


class Base(DeclarativeBase):
    """Declarative base for ParkSmart AI SQLAlchemy models."""


class ParkingLotORM(Base):
    """SQLAlchemy mapping for PARKING_LOT table."""

    __tablename__ = "PARKING_LOT"

    lot_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    area: Mapped[str] = mapped_column(String, nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    total_slots: Mapped[int] = mapped_column(Integer, nullable=False)
    occupied_slots: Mapped[int] = mapped_column(Integer, nullable=False)
    price_per_hour: Mapped[float] = mapped_column(Float, nullable=False)
    distance_m: Mapped[float] = mapped_column(Float, nullable=False)
    vehicle_types: Mapped[str] = mapped_column(String, nullable=False)
    dedicated_bays: Mapped[str] = mapped_column(String, nullable=False, default="")
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class LotVehicleSlotORM(Base):
    """SQLAlchemy mapping for LOT_VEHICLE_SLOTS table."""

    __tablename__ = "LOT_VEHICLE_SLOTS"

    lot_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("PARKING_LOT.lot_id", ondelete="CASCADE"), primary_key=True
    )
    vehicle_type: Mapped[str] = mapped_column(String, primary_key=True)
    total_slots: Mapped[int] = mapped_column(Integer, nullable=False)
    occupied_slots: Mapped[int] = mapped_column(Integer, nullable=False)


class OccupancyLogORM(Base):
    """SQLAlchemy mapping for OCCUPANCY_LOG table."""

    __tablename__ = "OCCUPANCY_LOG"

    log_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lot_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("PARKING_LOT.lot_id", ondelete="CASCADE"), nullable=False
    )
    timestamp: Mapped[str] = mapped_column(String, nullable=False)
    occupied_slots: Mapped[int] = mapped_column(Integer, nullable=False)
    occupancy_rate: Mapped[float] = mapped_column(Float, nullable=False)


class RecommendationORM(Base):
    """SQLAlchemy mapping for RECOMMENDATION table."""

    __tablename__ = "RECOMMENDATION"

    rec_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    vehicle_type: Mapped[str] = mapped_column(String, nullable=False)
    destination_area: Mapped[str] = mapped_column(String, nullable=False)
    weights_json: Mapped[str] = mapped_column(String, nullable=False)
    recommended_lot_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("PARKING_LOT.lot_id", ondelete="CASCADE"), nullable=False
    )
    score: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_demand: Mapped[str] = mapped_column(String, nullable=False)


class FeedbackORM(Base):
    """SQLAlchemy mapping for FEEDBACK table."""

    __tablename__ = "FEEDBACK"

    feedback_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rec_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("RECOMMENDATION.rec_id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    accepted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    comment: Mapped[str] = mapped_column(String, nullable=False, default="")
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class FacilityOverrideORM(Base):
    """Stores manual/verified availability & pricing updates for discovered Bengaluru facilities."""

    __tablename__ = "FACILITY_AVAILABILITY_OVERRIDE"

    place_id: Mapped[str] = mapped_column(String, primary_key=True)
    availability_status: Mapped[str] = mapped_column(String, nullable=False)
    available_slots: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_slots: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_per_hour: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)


class UserORM(Base):
    """Application users with role-based authorization ('USER' | 'ADMIN')."""

    __tablename__ = "users"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    full_name: Mapped[str] = mapped_column(String, nullable=False)
    email: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    phone: Mapped[str] = mapped_column(String, nullable=False, default="")
    password_hash: Mapped[str] = mapped_column(String, nullable=False, default="")
    role: Mapped[str] = mapped_column(String, nullable=False, default="USER")
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class RevokedTokenORM(Base):
    """Blacklisted JWT IDs (jti) invalidated via explicit user logout."""

    __tablename__ = "revoked_tokens"

    jti: Mapped[str] = mapped_column(String, primary_key=True)
    expires_at: Mapped[str] = mapped_column(String, nullable=False)


class UserCredentialORM(Base):
    """PBKDF2-hashed login credentials for authenticated operator/admin accounts."""

    __tablename__ = "user_credentials"

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True
    )
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    salt: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)


class ParkingFacilityORM(Base):
    """Managed or discovered parking facilities linked to slot inventory."""

    __tablename__ = "parking_facilities"

    facility_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    linked_lot_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("PARKING_LOT.lot_id", ondelete="SET NULL"), nullable=True, unique=True
    )
    place_id: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    address: Mapped[str] = mapped_column(String, nullable=False)
    area: Mapped[str] = mapped_column(String, nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    is_managed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class ParkingTariffORM(Base):
    """Per-facility, per-vehicle-type hourly parking tariff."""

    __tablename__ = "parking_tariffs"
    __table_args__ = (UniqueConstraint("facility_id", "vehicle_type", name="uq_tariff_fac_veh"),)

    tariff_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("parking_facilities.facility_id", ondelete="CASCADE"), nullable=False
    )
    vehicle_type: Mapped[str] = mapped_column(String, nullable=False)
    hourly_rate: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)


class ParkingSlotORM(Base):
    """Individual bookable parking slot inside a managed facility."""

    __tablename__ = "parking_slots"
    __table_args__ = (
        UniqueConstraint("facility_id", "slot_number", name="uq_slot_fac_num"),
        Index("idx_slot_facility_status", "facility_id", "status"),
    )

    slot_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("parking_facilities.facility_id", ondelete="CASCADE"), nullable=False
    )
    slot_number: Mapped[str] = mapped_column(String, nullable=False)
    vehicle_type: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="AVAILABLE")
    hourly_price: Mapped[float] = mapped_column(Float, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)


class BookingORM(Base):
    """Time-windowed parking slot reservation with deferred payment status."""

    __tablename__ = "bookings"
    __table_args__ = (
        Index(
            "idx_booking_slot_window",
            "slot_id",
            "booking_status",
            "entry_time",
            "exit_time",
        ),
        Index("idx_booking_user_status", "user_id", "booking_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    booking_id: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    slot_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("parking_slots.slot_id", ondelete="CASCADE"), nullable=False
    )
    facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("parking_facilities.facility_id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False
    )
    vehicle_type: Mapped[str] = mapped_column(String, nullable=False)
    vehicle_number: Mapped[str] = mapped_column(String, nullable=False)
    entry_time: Mapped[str] = mapped_column(String, nullable=False)
    exit_time: Mapped[str] = mapped_column(String, nullable=False)
    estimated_fee: Mapped[float] = mapped_column(Float, nullable=False)
    payment_status: Mapped[str] = mapped_column(String, nullable=False, default="DEFERRED")
    booking_status: Mapped[str] = mapped_column(String, nullable=False, default="CONFIRMED")
    qr_token: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)


class SQLAlchemyStore:
    """SQLAlchemy session manager for read-optimized analytics and ORM queries."""

    def __init__(self, db_path: str | Path) -> None:
        resolved = Path(db_path).resolve()
        self.engine = create_engine(
            f"sqlite:///{resolved.as_posix()}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(self.engine)
        self._migrate_users_table()
        self._session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)

    def _migrate_users_table(self) -> None:
        """Safely upgrade pre-existing SQLite users table with phone, password_hash, and email index."""
        with self.engine.begin() as conn:
            cols = {row[1] for row in conn.execute(text("PRAGMA table_info(users)")).fetchall()}
            if "phone" not in cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN phone TEXT NOT NULL DEFAULT ''"))
            if "password_hash" not in cols:
                conn.execute(
                    text("ALTER TABLE users ADD COLUMN password_hash TEXT NOT NULL DEFAULT ''")
                )
            conn.execute(text("UPDATE users SET role = 'USER' WHERE LOWER(role) = 'driver'"))
            conn.execute(text("UPDATE users SET role = 'ADMIN' WHERE LOWER(role) = 'admin'"))
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_users_email ON users(email)"))

    def upsert_facility_override(
        self,
        *,
        place_id: str,
        availability_status: str,
        available_slots: int | None,
        total_slots: int | None,
        price_per_hour: float | None,
        updated_at: str,
    ) -> dict[str, Any]:
        """Insert or update a manual availability/pricing override for a discovered facility."""
        with self.session() as sess:
            existing = sess.get(FacilityOverrideORM, place_id)
            if existing is None:
                existing = FacilityOverrideORM(
                    place_id=place_id,
                    availability_status=availability_status,
                    available_slots=available_slots,
                    total_slots=total_slots,
                    price_per_hour=price_per_hour,
                    updated_at=updated_at,
                )
                sess.add(existing)
            else:
                existing.availability_status = availability_status
                existing.available_slots = available_slots
                existing.total_slots = total_slots
                if price_per_hour is not None:
                    existing.price_per_hour = price_per_hour
                existing.updated_at = updated_at
        return {
            "place_id": place_id,
            "availability_status": availability_status,
            "available_slots": available_slots,
            "total_slots": total_slots,
            "price_per_hour": price_per_hour,
            "updated_at": updated_at,
        }

    def get_facility_overrides_map(self) -> dict[str, dict[str, Any]]:
        """Return all stored facility availability overrides keyed by place_id."""
        with self.session() as sess:
            rows = sess.scalars(select(FacilityOverrideORM)).all()
        return {
            row.place_id: {
                "availability_status": row.availability_status,
                "available_slots": row.available_slots,
                "total_slots": row.total_slots,
                "price_per_hour": row.price_per_hour,
                "updated_at": row.updated_at,
            }
            for row in rows
        }

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Provide a transactional SQLAlchemy session."""
        sess = self._session_factory()
        try:
            yield sess
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()

    def get_system_summary(self) -> dict[str, Any]:
        """Compute live system-wide occupancy & feedback summary via SQLAlchemy."""
        with self.session() as sess:
            lots = sess.scalars(select(ParkingLotORM)).all()
            total_lots = len(lots)
            open_lots = sum(1 for lot in lots if lot.is_open)
            total_slots = sum(lot.total_slots for lot in lots)
            occupied_slots = sum(lot.occupied_slots for lot in lots)
            available_slots = max(0, total_slots - occupied_slots)
            occupancy_pct = round((occupied_slots / total_slots) * 100.0, 1) if total_slots else 0.0

            rec_count = sess.scalar(select(func.count(RecommendationORM.rec_id))) or 0
            avg_rating = sess.scalar(select(func.avg(FeedbackORM.rating)))
            fb_count = sess.scalar(select(func.count(FeedbackORM.feedback_id))) or 0
            accepted_count = (
                sess.scalar(
                    select(func.count(FeedbackORM.feedback_id)).where(
                        FeedbackORM.accepted.is_(True)
                    )
                )
                or 0
            )
            acceptance_rate = round((accepted_count / fb_count) * 100.0, 1) if fb_count else None

        return {
            "total_lots": total_lots,
            "open_lots": open_lots,
            "total_slots": total_slots,
            "occupied_slots": occupied_slots,
            "available_slots": available_slots,
            "system_occupancy_pct": occupancy_pct,
            "recommendations_count": int(rec_count),
            "feedback_count": int(fb_count),
            "average_rating": round(float(avg_rating), 2) if avg_rating is not None else None,
            "acceptance_rate_pct": acceptance_rate,
        }
