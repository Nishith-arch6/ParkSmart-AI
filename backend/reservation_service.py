"""Concurrency-safe parking slot management, reservations, expiry, and QR confirmation."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from backend.auth_service import hash_password_bcrypt, is_admin_role, verify_password_bcrypt
from backend.orm import (
    BookingORM,
    FeedbackORM,
    OccupancyLogORM,
    ParkingFacilityORM,
    ParkingLotORM,
    ParkingSlotORM,
    ParkingTariffORM,
    RecommendationORM,
    SQLAlchemyStore,
    UserCredentialORM,
    UserORM,
)
from modules.availability import AvailabilityManager

SLOT_STATUSES: frozenset[str] = frozenset(
    {"AVAILABLE", "RESERVED", "OCCUPIED", "HELD", "MAINTENANCE", "UNKNOWN"}
)
BOOKING_STATUSES: frozenset[str] = frozenset(
    {"CONFIRMED", "CHECKED_IN", "COMPLETED", "CANCELLED", "EXPIRED"}
)
ACTIVE_BOOKING_STATUSES: tuple[str, ...] = ("CONFIRMED", "CHECKED_IN")

CONFLICT_MESSAGE = "This parking slot is no longer available. Please select another slot."


class SlotConflictError(Exception):
    """Raised when a slot is occupied, unavailable, or already booked for an overlapping window."""


class AuthorizationError(Exception):
    """Raised when a user lacks permission for a requested operation."""


class AuthenticationError(Exception):
    """Raised when login credentials or admin session tokens are invalid."""


def _auth_secret() -> bytes:
    return os.getenv("PARKSMART_ADMIN_SECRET", "parksmart-ai-admin-session-secret-2026").encode(
        "utf-8"
    )


def _hash_password(password: str, salt: str) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return dk.hex()


def _sign_admin_token(user_id: int, username: str, ttl_hours: int = 12) -> tuple[str, str]:
    exp_dt = datetime.now(timezone.utc) + timedelta(hours=ttl_hours)
    exp_iso = _normalize_iso(exp_dt)
    payload = json.dumps(
        {"uid": user_id, "usr": username, "role": "admin", "exp": int(exp_dt.timestamp())},
        separators=(",", ":"),
    ).encode("utf-8")
    b64 = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    sig = hmac.new(_auth_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}", exp_iso


def _parse_iso_utc(raw: str) -> datetime:
    cleaned = raw.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _sign_qr_token(
    *,
    booking_id: str,
    facility_id: int,
    slot_id: int,
    slot_number: str,
    entry_time: str,
    exit_time: str,
) -> str:
    secret = os.getenv("PARKSMART_QR_SECRET", "parksmart-ai-booking-hmac-2026").encode("utf-8")
    raw_msg = f"{booking_id}|{facility_id}|{slot_id}|{entry_time}|{exit_time}".encode()
    sig = hmac.new(secret, raw_msg, hashlib.sha256).hexdigest()[:16]
    payload = {
        "ref": booking_id,
        "fac": facility_id,
        "slot": slot_number,
        "in": entry_time,
        "out": exit_time,
        "sig": sig,
    }
    return json.dumps(payload, separators=(",", ":"))


class ReservationService:
    """Manages individual parking slots, tariffs, bookings, expiry, and role checks."""

    def __init__(self, store: SQLAlchemyStore, availability: AvailabilityManager) -> None:
        self.store = store
        self.availability = availability
        self._lock = threading.RLock()
        self.seed_defaults()

    def seed_defaults(self) -> None:
        """Seed default driver/admin users and sync managed ParkingLots into facilities & slots."""
        now_iso = _normalize_iso(datetime.now(timezone.utc))
        with self._lock, self.store.session() as sess:
            if sess.scalar(select(UserORM.user_id).limit(1)) is None:
                sess.add_all(
                    [
                        UserORM(
                            username="driver_1",
                            full_name="Aarav Sharma",
                            email="aarav@parksmart.ai",
                            phone="+919800000001",
                            role="USER",
                            created_at=now_iso,
                        ),
                        UserORM(
                            username="driver_2",
                            full_name="Diya Nair",
                            email="diya@parksmart.ai",
                            phone="+919800000002",
                            role="USER",
                            created_at=now_iso,
                        ),
                        UserORM(
                            username="admin_ops",
                            full_name="Operations Admin",
                            email="admin@parksmart.ai",
                            phone="+919800000003",
                            role="ADMIN",
                            created_at=now_iso,
                        ),
                    ]
                )
                sess.flush()

            # Hash env-configured admin bootstrap password with bcrypt when provided
            env_admin_pw = os.getenv("PARKSMART_ADMIN_PASSWORD", "").strip()
            if env_admin_pw:
                admins = sess.scalars(select(UserORM)).all()
                for admin_user in admins:
                    if not is_admin_role(admin_user.role):
                        continue
                    admin_user.password_hash = hash_password_bcrypt(env_admin_pw)
                    cred = sess.get(UserCredentialORM, admin_user.user_id)
                    salt = uuid.uuid4().hex
                    if cred is None:
                        sess.add(
                            UserCredentialORM(
                                user_id=admin_user.user_id,
                                password_hash=_hash_password(env_admin_pw, salt),
                                salt=salt,
                                updated_at=now_iso,
                            )
                        )
                    else:
                        cred.password_hash = _hash_password(env_admin_pw, salt)
                        cred.salt = salt
                        cred.updated_at = now_iso
                sess.flush()

            lots = self.availability.get_all_lots()
            for lot in lots:
                place_id = f"sqlite_lot:{lot.lot_id}"
                fac = sess.scalar(
                    select(ParkingFacilityORM).where(ParkingFacilityORM.place_id == place_id)
                )
                if fac is None:
                    fac = ParkingFacilityORM(
                        linked_lot_id=lot.lot_id,
                        place_id=place_id,
                        name=lot.name,
                        address=f"{lot.area}, Bengaluru (Simulated Inventory)",
                        area=lot.area,
                        latitude=lot.latitude,
                        longitude=lot.longitude,
                        is_managed=True,
                        is_simulated=True,
                        is_open=lot.is_open,
                        created_at=now_iso,
                    )
                    sess.add(fac)
                    sess.flush()

                    # Seed tariffs per supported vehicle type
                    mults = {"bike": 0.5, "car": 1.0, "ev": 1.1, "suv": 1.25}
                    for vtype in lot.vehicle_types:
                        rate = round(max(10.0, lot.price_per_hour * mults.get(vtype, 1.0)), 2)
                        sess.add(
                            ParkingTariffORM(
                                facility_id=fac.facility_id,
                                vehicle_type=vtype,
                                hourly_rate=rate,
                                updated_at=now_iso,
                            )
                        )

                    # Seed 12 representative numbered slots matching lot occupancy ratio
                    slot_count = 12
                    occ_target = min(
                        slot_count - 2 if lot.available_slots > 0 else slot_count,
                        max(0, int(round(lot.occupancy_rate * slot_count))),
                    )
                    vlist = list(lot.vehicle_types) or ["car"]
                    for idx in range(slot_count):
                        vtype = vlist[idx % len(vlist)]
                        prefix = "EV" if vtype == "ev" else ("B" if vtype == "bike" else "A")
                        slot_num = f"{prefix}-{idx + 1:02d}"
                        rate = round(max(10.0, lot.price_per_hour * mults.get(vtype, 1.0)), 2)
                        status = "OCCUPIED" if idx < occ_target else "AVAILABLE"
                        sess.add(
                            ParkingSlotORM(
                                facility_id=fac.facility_id,
                                slot_number=slot_num,
                                vehicle_type=vtype,
                                status=status,
                                hourly_price=rate,
                                is_simulated=True,
                                updated_at=now_iso,
                            )
                        )

    def _refresh_slot_status(self, sess: Session, slot: ParkingSlotORM, now_iso: str) -> None:
        """Restore slot to AVAILABLE only when no active/upcoming booking exists and not OCCUPIED/MAINTENANCE."""
        if slot.status in ("OCCUPIED", "MAINTENANCE", "UNKNOWN"):
            return
        remaining = sess.scalar(
            select(BookingORM.id)
            .where(
                BookingORM.slot_id == slot.slot_id,
                BookingORM.booking_status.in_(ACTIVE_BOOKING_STATUSES),
            )
            .limit(1)
        )
        new_status = "RESERVED" if remaining is not None else "AVAILABLE"
        if slot.status != new_status:
            slot.status = new_status
            slot.updated_at = now_iso

    def _expire_stale_bookings_in_session(
        self, sess: Session, now: datetime | None = None
    ) -> list[str]:
        """Expire CONFIRMED bookings whose exit_time has passed; never expire future bookings."""
        now_dt = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        now_iso = _normalize_iso(now_dt)

        candidates = sess.scalars(
            select(BookingORM).where(BookingORM.booking_status == "CONFIRMED")
        ).all()
        expired_ids: list[str] = []
        affected_slot_ids: set[int] = set()

        for booking in candidates:
            exit_dt = _parse_iso_utc(booking.exit_time)
            if exit_dt <= now_dt:
                booking.booking_status = "EXPIRED"
                booking.updated_at = now_iso
                expired_ids.append(booking.booking_id)
                affected_slot_ids.add(booking.slot_id)

        sess.flush()
        for sid in affected_slot_ids:
            slot = sess.get(ParkingSlotORM, sid)
            if slot is not None:
                self._refresh_slot_status(sess, slot, now_iso)
        return expired_ids

    def expire_stale_bookings(self, now: datetime | None = None) -> list[str]:
        """Public transaction wrapper to expire past-due reservations."""
        with self._lock, self.store.session() as sess:
            return self._expire_stale_bookings_in_session(sess, now=now)

    def _compute_linked_lot_occ(
        self, sess: Session, facility: ParkingFacilityORM
    ) -> tuple[int, int] | None:
        """Compute target PARKING_LOT.occupied_slots without opening a nested SQLite write lock."""
        if facility.linked_lot_id is None:
            return None
        lot = self.availability.get_lot(facility.linked_lot_id)
        if lot is None or lot.total_slots <= 0:
            return None
        slots = sess.scalars(
            select(ParkingSlotORM).where(ParkingSlotORM.facility_id == facility.facility_id)
        ).all()
        if not slots:
            return None
        busy = sum(1 for s in slots if s.status in ("OCCUPIED", "RESERVED", "MAINTENANCE"))
        avail = sum(1 for s in slots if s.status == "AVAILABLE")
        ratio = busy / len(slots)
        mapped_occ = int(round(ratio * lot.total_slots))
        if avail > 0 and mapped_occ >= lot.total_slots:
            mapped_occ = lot.total_slots - 1
        mapped_occ = max(0, min(lot.total_slots, mapped_occ))
        if mapped_occ != lot.occupied_slots:
            return (lot.lot_id, mapped_occ)
        return None

    def list_users(self) -> list[dict[str, Any]]:
        """Return seeded users for role switching and driver identification."""
        with self.store.session() as sess:
            rows = sess.scalars(select(UserORM).order_by(UserORM.user_id.asc())).all()
        return [
            {
                "user_id": u.user_id,
                "username": u.username,
                "full_name": u.full_name,
                "email": u.email,
                "role": u.role,
            }
            for u in rows
        ]

    def get_user(self, user_id: int) -> UserORM | None:
        """Fetch user by ID."""
        with self.store.session() as sess:
            return sess.get(UserORM, user_id)

    def list_managed_facilities(self) -> list[dict[str, Any]]:
        """Return all managed facilities with live slot counts by status."""
        with self._lock, self.store.session() as sess:
            self._expire_stale_bookings_in_session(sess)
            facs = sess.scalars(
                select(ParkingFacilityORM).order_by(ParkingFacilityORM.facility_id.asc())
            ).all()
            out: list[dict[str, Any]] = []
            for f in facs:
                slots = sess.scalars(
                    select(ParkingSlotORM).where(ParkingSlotORM.facility_id == f.facility_id)
                ).all()
                tariffs = sess.scalars(
                    select(ParkingTariffORM).where(ParkingTariffORM.facility_id == f.facility_id)
                ).all()
                out.append(
                    {
                        "facility_id": f.facility_id,
                        "linked_lot_id": f.linked_lot_id,
                        "place_id": f.place_id,
                        "name": f.name,
                        "address": f.address,
                        "area": f.area,
                        "latitude": f.latitude,
                        "longitude": f.longitude,
                        "is_managed": f.is_managed,
                        "is_simulated": f.is_simulated,
                        "is_open": f.is_open,
                        "slot_summary": {
                            "total": len(slots),
                            "available": sum(1 for s in slots if s.status == "AVAILABLE"),
                            "reserved": sum(1 for s in slots if s.status == "RESERVED"),
                            "occupied": sum(1 for s in slots if s.status == "OCCUPIED"),
                            "maintenance": sum(
                                1 for s in slots if s.status in ("MAINTENANCE", "UNKNOWN")
                            ),
                        },
                        "tariffs": {t.vehicle_type: t.hourly_rate for t in tariffs},
                    }
                )
            return out

    def get_facility_slots(
        self,
        *,
        place_id: str | None = None,
        facility_id: int | None = None,
        entry_time: str | None = None,
        exit_time: str | None = None,
    ) -> dict[str, Any] | None:
        """Return managed facility details + individual slots (checking window overlap if provided)."""
        req_entry = _parse_iso_utc(entry_time) if entry_time else None
        req_exit = _parse_iso_utc(exit_time) if exit_time else None

        with self._lock, self.store.session() as sess:
            self._expire_stale_bookings_in_session(sess)
            fac: ParkingFacilityORM | None = None
            if facility_id is not None:
                fac = sess.get(ParkingFacilityORM, facility_id)
            elif place_id is not None:
                fac = sess.scalar(
                    select(ParkingFacilityORM).where(ParkingFacilityORM.place_id == place_id)
                )
            if fac is None:
                return None

            slots = sess.scalars(
                select(ParkingSlotORM)
                .where(ParkingSlotORM.facility_id == fac.facility_id)
                .order_by(ParkingSlotORM.slot_number.asc())
            ).all()
            tariffs = sess.scalars(
                select(ParkingTariffORM).where(ParkingTariffORM.facility_id == fac.facility_id)
            ).all()

            active_bookings = sess.scalars(
                select(BookingORM).where(
                    BookingORM.facility_id == fac.facility_id,
                    BookingORM.booking_status.in_(ACTIVE_BOOKING_STATUSES),
                )
            ).all()

            slot_items: list[dict[str, Any]] = []
            for s in slots:
                s_bookings = [b for b in active_bookings if b.slot_id == s.slot_id]
                available_for_window = s.status not in (
                    "OCCUPIED",
                    "HELD",
                    "MAINTENANCE",
                    "UNKNOWN",
                )
                if available_for_window and req_entry is not None and req_exit is not None:
                    for b in s_bookings:
                        b_in = _parse_iso_utc(b.entry_time)
                        b_out = _parse_iso_utc(b.exit_time)
                        if b_in < req_exit and b_out > req_entry:
                            available_for_window = False
                            break

                slot_items.append(
                    {
                        "slot_id": s.slot_id,
                        "facility_id": s.facility_id,
                        "slot_number": s.slot_number,
                        "vehicle_type": s.vehicle_type,
                        "status": s.status,
                        "hourly_price": s.hourly_price,
                        "is_simulated": s.is_simulated,
                        "available_for_window": available_for_window,
                        "updated_at": s.updated_at,
                    }
                )

            return {
                "facility_id": fac.facility_id,
                "linked_lot_id": fac.linked_lot_id,
                "place_id": fac.place_id,
                "name": fac.name,
                "address": fac.address,
                "area": fac.area,
                "latitude": fac.latitude,
                "longitude": fac.longitude,
                "is_managed": fac.is_managed,
                "is_simulated": fac.is_simulated,
                "is_open": fac.is_open,
                "tariffs": {t.vehicle_type: t.hourly_rate for t in tariffs},
                "slots": slot_items,
            }

    def onboard_discovered_facility(
        self,
        *,
        place_id: str,
        name: str,
        address: str,
        area: str,
        latitude: float,
        longitude: float,
        facility_type: str = "Public Parking Facility",
        price_per_hour: float | None = None,
        entry_time: str | None = None,
        exit_time: str | None = None,
    ) -> dict[str, Any]:
        """Provision simulated demonstration bays for a discovered facility on demand."""
        clean_pid = place_id.strip()
        with self._lock, self.store.session() as sess:
            existing = sess.scalar(
                select(ParkingFacilityORM).where(ParkingFacilityORM.place_id == clean_pid)
            )
            if existing is None:
                now_iso = _normalize_iso(datetime.now(timezone.utc))
                is_inner = "inner" in facility_type.lower() or "street" in facility_type.lower()
                base_rate = (
                    float(price_per_hour)
                    if price_per_hour is not None and price_per_hour > 0
                    else (20.0 if is_inner else 30.0)
                )
                display_addr = address.strip() or f"{area}, Bengaluru"
                if "simulated" not in display_addr.lower():
                    display_addr = f"{display_addr} (Simulated Demo Bays)"
                fac = ParkingFacilityORM(
                    linked_lot_id=None,
                    place_id=clean_pid,
                    name=name.strip()[:255] or "Bengaluru Parking Facility",
                    address=display_addr[:500],
                    area=area.strip()[:120] or "Bengaluru",
                    latitude=float(latitude),
                    longitude=float(longitude),
                    is_managed=True,
                    is_simulated=True,
                    is_open=True,
                    created_at=now_iso,
                )
                sess.add(fac)
                sess.flush()

                mults = {"bike": 0.5, "car": 1.0, "ev": 1.1, "suv": 1.25}
                for vtype, mult in mults.items():
                    sess.add(
                        ParkingTariffORM(
                            facility_id=fac.facility_id,
                            vehicle_type=vtype,
                            hourly_rate=round(max(10.0, base_rate * mult), 2),
                            updated_at=now_iso,
                        )
                    )

                # Seed 12 numbered demonstration bays covering car, bike, ev, and suv
                bay_specs = [
                    ("P-01", "car", "OCCUPIED"),
                    ("P-02", "car", "AVAILABLE"),
                    ("P-03", "car", "AVAILABLE"),
                    ("P-04", "car", "AVAILABLE"),
                    ("B-05", "bike", "OCCUPIED"),
                    ("B-06", "bike", "AVAILABLE"),
                    ("B-07", "bike", "AVAILABLE"),
                    ("EV-08", "ev", "AVAILABLE"),
                    ("EV-09", "ev", "AVAILABLE"),
                    ("S-10", "suv", "OCCUPIED"),
                    ("S-11", "suv", "AVAILABLE"),
                    ("S-12", "suv", "AVAILABLE"),
                ]
                for slot_num, vtype, st in bay_specs:
                    rate = round(max(10.0, base_rate * mults[vtype]), 2)
                    sess.add(
                        ParkingSlotORM(
                            facility_id=fac.facility_id,
                            slot_number=slot_num,
                            vehicle_type=vtype,
                            status=st,
                            hourly_price=rate,
                            is_simulated=True,
                            updated_at=now_iso,
                        )
                    )
        res = self.get_facility_slots(
            place_id=clean_pid, entry_time=entry_time, exit_time=exit_time
        )
        assert res is not None
        return res

    def create_reservation(
        self,
        *,
        slot_id: int,
        user_id: int,
        vehicle_type: str,
        vehicle_number: str,
        entry_time: str,
        exit_time: str,
    ) -> dict[str, Any]:
        """Reserve an individual slot with BEGIN IMMEDIATE transaction & overlap locking."""
        req_entry_dt = _parse_iso_utc(entry_time)
        req_exit_dt = _parse_iso_utc(exit_time)
        if req_exit_dt <= req_entry_dt:
            raise ValueError("Exit date/time must be after entry date/time.")
        duration_hours = (req_exit_dt - req_entry_dt).total_seconds() / 3600.0
        if duration_hours < 0.25:
            raise ValueError("Minimum reservation duration is 15 minutes.")

        req_entry_iso = _normalize_iso(req_entry_dt)
        req_exit_iso = _normalize_iso(req_exit_dt)
        vtype = vehicle_type.strip().lower()
        vnum = vehicle_number.strip().upper()
        if not vnum:
            raise ValueError("Vehicle registration number is required.")

        sync_target: tuple[int, int] | None = None
        with self._lock:
            with self.store.session() as sess:
                # SQLite write-lock transaction to serialize concurrent booking requests safely
                sess.execute(text("BEGIN IMMEDIATE"))
                now_dt = datetime.now(timezone.utc)
                now_iso = _normalize_iso(now_dt)
                self._expire_stale_bookings_in_session(sess, now=now_dt)

                user = sess.get(UserORM, user_id)
                if user is None:
                    raise ValueError(f"User {user_id} not found.")

                slot = sess.get(ParkingSlotORM, slot_id)
                if slot is None:
                    raise ValueError(f"Parking slot {slot_id} not found.")

                facility = sess.get(ParkingFacilityORM, slot.facility_id)
                if facility is None or not facility.is_managed or not facility.is_open:
                    raise SlotConflictError(CONFLICT_MESSAGE)

                if slot.status in ("OCCUPIED", "HELD", "MAINTENANCE", "UNKNOWN"):
                    raise SlotConflictError(CONFLICT_MESSAGE)

                if slot.vehicle_type != vtype:
                    raise ValueError(
                        f"Slot {slot.slot_number} is designated for '{slot.vehicle_type.upper()}', "
                        f"not '{vtype.upper()}'."
                    )

                # Check interval overlap against all CONFIRMED / CHECKED_IN bookings on this slot
                existing = sess.scalars(
                    select(BookingORM).where(
                        BookingORM.slot_id == slot_id,
                        BookingORM.booking_status.in_(ACTIVE_BOOKING_STATUSES),
                    )
                ).all()
                for b in existing:
                    b_in = _parse_iso_utc(b.entry_time)
                    b_out = _parse_iso_utc(b.exit_time)
                    if b_in < req_exit_dt and b_out > req_entry_dt:
                        raise SlotConflictError(CONFLICT_MESSAGE)

                tariff = sess.scalar(
                    select(ParkingTariffORM).where(
                        ParkingTariffORM.facility_id == facility.facility_id,
                        ParkingTariffORM.vehicle_type == vtype,
                    )
                )
                hourly_rate = tariff.hourly_rate if tariff is not None else slot.hourly_price
                estimated_fee = round(max(0.5, duration_hours) * hourly_rate, 2)

                booking_id = f"PKSM-{now_dt.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
                qr_token = _sign_qr_token(
                    booking_id=booking_id,
                    facility_id=facility.facility_id,
                    slot_id=slot.slot_id,
                    slot_number=slot.slot_number,
                    entry_time=req_entry_iso,
                    exit_time=req_exit_iso,
                )

                booking = BookingORM(
                    booking_id=booking_id,
                    slot_id=slot.slot_id,
                    facility_id=facility.facility_id,
                    user_id=user.user_id,
                    vehicle_type=vtype,
                    vehicle_number=vnum,
                    entry_time=req_entry_iso,
                    exit_time=req_exit_iso,
                    estimated_fee=estimated_fee,
                    payment_status="DEFERRED",
                    booking_status="CONFIRMED",
                    qr_token=qr_token,
                    created_at=now_iso,
                    updated_at=now_iso,
                )
                sess.add(booking)

                if slot.status == "AVAILABLE":
                    slot.status = "RESERVED"
                    slot.updated_at = now_iso

                sess.flush()
                sync_target = self._compute_linked_lot_occ(sess, facility)
                result = self._serialize_booking(sess, booking)

            if sync_target is not None:
                self.availability.update_occupancy(*sync_target)
            return result

    def _serialize_booking(self, sess: Session, booking: BookingORM) -> dict[str, Any]:
        fac = sess.get(ParkingFacilityORM, booking.facility_id)
        slot = sess.get(ParkingSlotORM, booking.slot_id)
        user = sess.get(UserORM, booking.user_id)
        return {
            "booking_id": booking.booking_id,
            "slot_id": booking.slot_id,
            "slot_number": slot.slot_number if slot else f"#{booking.slot_id}",
            "slot_status": slot.status if slot else "UNKNOWN",
            "facility_id": booking.facility_id,
            "place_id": fac.place_id if fac else None,
            "facility_name": fac.name if fac else "Managed Facility",
            "facility_address": fac.address if fac else "",
            "facility_latitude": fac.latitude if fac else 12.9716,
            "facility_longitude": fac.longitude if fac else 77.5946,
            "is_simulated": fac.is_simulated if fac else True,
            "user_id": booking.user_id,
            "user_name": user.full_name if user else "Driver",
            "vehicle_type": booking.vehicle_type,
            "vehicle_number": booking.vehicle_number,
            "entry_time": booking.entry_time,
            "exit_time": booking.exit_time,
            "estimated_fee": booking.estimated_fee,
            "payment_status": booking.payment_status,
            "booking_status": booking.booking_status,
            "qr_token": booking.qr_token,
            "created_at": booking.created_at,
            "updated_at": booking.updated_at,
        }

    def list_user_bookings(self, user_id: int) -> list[dict[str, Any]]:
        """Return all bookings for a specific user ordered newest first."""
        with self._lock, self.store.session() as sess:
            self._expire_stale_bookings_in_session(sess)
            rows = sess.scalars(
                select(BookingORM)
                .where(BookingORM.user_id == user_id)
                .order_by(BookingORM.id.desc())
            ).all()
            return [self._serialize_booking(sess, b) for b in rows]

    def get_booking(self, booking_id: str) -> dict[str, Any] | None:
        """Fetch a single booking by reference ID."""
        with self._lock, self.store.session() as sess:
            self._expire_stale_bookings_in_session(sess)
            booking = sess.scalar(select(BookingORM).where(BookingORM.booking_id == booking_id))
            if booking is None:
                return None
            return self._serialize_booking(sess, booking)

    def list_all_bookings(self, search_booking_id: str | None = None) -> list[dict[str, Any]]:
        """Admin view: list all reservations, optionally filtered by booking ID."""
        with self._lock, self.store.session() as sess:
            self._expire_stale_bookings_in_session(sess)
            stmt = select(BookingORM).order_by(BookingORM.id.desc())
            if search_booking_id and search_booking_id.strip():
                stmt = stmt.where(BookingORM.booking_id.ilike(f"%{search_booking_id.strip()}%"))
            rows = sess.scalars(stmt).all()
            return [self._serialize_booking(sess, b) for b in rows]

    def cancel_reservation(
        self,
        *,
        booking_id: str,
        actor_user_id: int,
        actor_role: str,
    ) -> dict[str, Any]:
        """Cancel a CONFIRMED reservation (by owner or admin) and restore slot if uncontested."""
        sync_target: tuple[int, int] | None = None
        with self._lock:
            with self.store.session() as sess:
                now_iso = _normalize_iso(datetime.now(timezone.utc))
                self._expire_stale_bookings_in_session(sess)

                booking = sess.scalar(select(BookingORM).where(BookingORM.booking_id == booking_id))
                if booking is None:
                    raise ValueError(f"Booking '{booking_id}' not found.")

                if not is_admin_role(actor_role) and booking.user_id != actor_user_id:
                    raise AuthorizationError(
                        "You do not have permission to cancel this reservation."
                    )

                if booking.booking_status != "CONFIRMED":
                    raise ValueError(
                        f"Only CONFIRMED bookings can be cancelled (current: {booking.booking_status})."
                    )

                booking.booking_status = "CANCELLED"
                booking.updated_at = now_iso
                sess.flush()

                slot = sess.get(ParkingSlotORM, booking.slot_id)
                if slot is not None:
                    self._refresh_slot_status(sess, slot, now_iso)
                fac = sess.get(ParkingFacilityORM, booking.facility_id)
                if fac is not None:
                    sync_target = self._compute_linked_lot_occ(sess, fac)
                result = self._serialize_booking(sess, booking)

            if sync_target is not None:
                self.availability.update_occupancy(*sync_target)
            return result

    def admin_checkin(self, booking_id: str) -> dict[str, Any]:
        """Mark a CONFIRMED booking as CHECKED_IN and set its slot to OCCUPIED."""
        sync_target: tuple[int, int] | None = None
        with self._lock:
            with self.store.session() as sess:
                now_iso = _normalize_iso(datetime.now(timezone.utc))
                booking = sess.scalar(select(BookingORM).where(BookingORM.booking_id == booking_id))
                if booking is None:
                    raise ValueError(f"Booking '{booking_id}' not found.")
                if booking.booking_status != "CONFIRMED":
                    raise ValueError(f"Cannot check in booking in status {booking.booking_status}.")
                booking.booking_status = "CHECKED_IN"
                booking.updated_at = now_iso
                slot = sess.get(ParkingSlotORM, booking.slot_id)
                if slot is not None:
                    slot.status = "OCCUPIED"
                    slot.updated_at = now_iso
                sess.flush()
                fac = sess.get(ParkingFacilityORM, booking.facility_id)
                if fac is not None:
                    sync_target = self._compute_linked_lot_occ(sess, fac)
                result = self._serialize_booking(sess, booking)

            if sync_target is not None:
                self.availability.update_occupancy(*sync_target)
            return result

    def admin_checkout(self, booking_id: str) -> dict[str, Any]:
        """Mark a CHECKED_IN (or active) booking COMPLETED and restore slot availability."""
        sync_target: tuple[int, int] | None = None
        with self._lock:
            with self.store.session() as sess:
                now_iso = _normalize_iso(datetime.now(timezone.utc))
                booking = sess.scalar(select(BookingORM).where(BookingORM.booking_id == booking_id))
                if booking is None:
                    raise ValueError(f"Booking '{booking_id}' not found.")
                if booking.booking_status not in ("CHECKED_IN", "CONFIRMED"):
                    raise ValueError(
                        f"Cannot check out booking in status {booking.booking_status}."
                    )
                booking.booking_status = "COMPLETED"
                booking.updated_at = now_iso
                sess.flush()

                slot = sess.get(ParkingSlotORM, booking.slot_id)
                if slot is not None:
                    # Clear OCCUPIED state before recomputing remaining reservations
                    if slot.status == "OCCUPIED":
                        slot.status = "AVAILABLE"
                    self._refresh_slot_status(sess, slot, now_iso)
                fac = sess.get(ParkingFacilityORM, booking.facility_id)
                if fac is not None:
                    sync_target = self._compute_linked_lot_occ(sess, fac)
                result = self._serialize_booking(sess, booking)

            if sync_target is not None:
                self.availability.update_occupancy(*sync_target)
            return result

    def admin_create_slot(
        self,
        *,
        facility_id: int,
        slot_number: str,
        vehicle_type: str,
        hourly_price: float,
        status: str = "AVAILABLE",
    ) -> dict[str, Any]:
        """Admin: add an individual parking slot to a managed facility."""
        st = status.strip().upper()
        if st not in SLOT_STATUSES:
            raise ValueError(f"Invalid slot status '{status}'.")
        vtype = vehicle_type.strip().lower()
        now_iso = _normalize_iso(datetime.now(timezone.utc))
        sync_target: tuple[int, int] | None = None
        with self._lock:
            with self.store.session() as sess:
                fac = sess.get(ParkingFacilityORM, facility_id)
                if fac is None:
                    raise ValueError(f"Facility {facility_id} not found.")
                slot = ParkingSlotORM(
                    facility_id=facility_id,
                    slot_number=slot_number.strip().upper(),
                    vehicle_type=vtype,
                    status=st,
                    hourly_price=float(hourly_price),
                    is_simulated=fac.is_simulated,
                    updated_at=now_iso,
                )
                sess.add(slot)
                sess.flush()
                sync_target = self._compute_linked_lot_occ(sess, fac)
                result = {
                    "slot_id": slot.slot_id,
                    "facility_id": slot.facility_id,
                    "slot_number": slot.slot_number,
                    "vehicle_type": slot.vehicle_type,
                    "status": slot.status,
                    "hourly_price": slot.hourly_price,
                    "is_simulated": slot.is_simulated,
                    "updated_at": slot.updated_at,
                }

            if sync_target is not None:
                self.availability.update_occupancy(*sync_target)
            return result

    def admin_update_slot(
        self,
        slot_id: int,
        *,
        status: str | None = None,
        hourly_price: float | None = None,
        vehicle_type: str | None = None,
    ) -> dict[str, Any]:
        """Admin: update slot operational status, hourly price, or vehicle type."""
        now_iso = _normalize_iso(datetime.now(timezone.utc))
        sync_target: tuple[int, int] | None = None
        with self._lock:
            with self.store.session() as sess:
                slot = sess.get(ParkingSlotORM, slot_id)
                if slot is None:
                    raise ValueError(f"Slot {slot_id} not found.")
                if status is not None:
                    st = status.strip().upper()
                    if st not in SLOT_STATUSES:
                        raise ValueError(f"Invalid slot status '{status}'.")
                    slot.status = st
                if hourly_price is not None:
                    slot.hourly_price = float(hourly_price)
                if vehicle_type is not None:
                    slot.vehicle_type = vehicle_type.strip().lower()
                slot.updated_at = now_iso
                sess.flush()
                fac = sess.get(ParkingFacilityORM, slot.facility_id)
                if fac is not None:
                    sync_target = self._compute_linked_lot_occ(sess, fac)
                result = {
                    "slot_id": slot.slot_id,
                    "facility_id": slot.facility_id,
                    "slot_number": slot.slot_number,
                    "vehicle_type": slot.vehicle_type,
                    "status": slot.status,
                    "hourly_price": slot.hourly_price,
                    "is_simulated": slot.is_simulated,
                    "updated_at": slot.updated_at,
                }

            if sync_target is not None:
                self.availability.update_occupancy(*sync_target)
            return result

    def admin_update_tariff(
        self,
        *,
        facility_id: int,
        vehicle_type: str,
        hourly_rate: float,
    ) -> dict[str, Any]:
        """Admin: upsert per-vehicle hourly tariff and update matching slots."""
        vtype = vehicle_type.strip().lower()
        now_iso = _normalize_iso(datetime.now(timezone.utc))
        linked_lot_id: int | None = None
        with self._lock:
            with self.store.session() as sess:
                fac = sess.get(ParkingFacilityORM, facility_id)
                if fac is None:
                    raise ValueError(f"Facility {facility_id} not found.")
                linked_lot_id = fac.linked_lot_id
                tariff = sess.scalar(
                    select(ParkingTariffORM).where(
                        ParkingTariffORM.facility_id == facility_id,
                        ParkingTariffORM.vehicle_type == vtype,
                    )
                )
                if tariff is None:
                    tariff = ParkingTariffORM(
                        facility_id=facility_id,
                        vehicle_type=vtype,
                        hourly_rate=float(hourly_rate),
                        updated_at=now_iso,
                    )
                    sess.add(tariff)
                else:
                    tariff.hourly_rate = float(hourly_rate)
                    tariff.updated_at = now_iso

                matching_slots = sess.scalars(
                    select(ParkingSlotORM).where(
                        ParkingSlotORM.facility_id == facility_id,
                        ParkingSlotORM.vehicle_type == vtype,
                    )
                ).all()
                for s in matching_slots:
                    s.hourly_price = float(hourly_rate)
                    s.updated_at = now_iso

            if vtype == "car" and linked_lot_id is not None:
                self.availability.edit_lot(linked_lot_id, price_per_hour=float(hourly_rate))

            return {
                "facility_id": facility_id,
                "vehicle_type": vtype,
                "hourly_rate": float(hourly_rate),
                "updated_at": now_iso,
            }

    def get_reservation_stats(self) -> dict[str, Any]:
        """Compute live reservation statistics for the Admin Dashboard."""
        with self._lock, self.store.session() as sess:
            self._expire_stale_bookings_in_session(sess)
            bookings = sess.scalars(select(BookingORM)).all()
            slots = sess.scalars(select(ParkingSlotORM)).all()
            return {
                "total_bookings": len(bookings),
                "confirmed": sum(1 for b in bookings if b.booking_status == "CONFIRMED"),
                "checked_in": sum(1 for b in bookings if b.booking_status == "CHECKED_IN"),
                "completed": sum(1 for b in bookings if b.booking_status == "COMPLETED"),
                "cancelled": sum(1 for b in bookings if b.booking_status == "CANCELLED"),
                "expired": sum(1 for b in bookings if b.booking_status == "EXPIRED"),
                "projected_fee_total": round(
                    sum(
                        b.estimated_fee
                        for b in bookings
                        if b.booking_status in ("CONFIRMED", "CHECKED_IN", "COMPLETED")
                    ),
                    2,
                ),
                "total_managed_slots": len(slots),
                "slots_available": sum(1 for s in slots if s.status == "AVAILABLE"),
                "slots_reserved": sum(1 for s in slots if s.status == "RESERVED"),
                "slots_occupied": sum(1 for s in slots if s.status == "OCCUPIED"),
                "slots_maintenance": sum(
                    1 for s in slots if s.status in ("MAINTENANCE", "UNKNOWN")
                ),
            }

    def authenticate_admin(self, identifier: str, password: str) -> dict[str, Any]:
        """Verify admin username/email and password against PBKDF2 hash and issue session token."""
        ident = identifier.strip().lower()
        if not ident or not password:
            raise AuthenticationError("Username/email and password are required.")

        with self.store.session() as sess:
            user = sess.scalar(
                select(UserORM).where(
                    or_(UserORM.username == ident, UserORM.email == ident),
                )
            )
            if user is None or not is_admin_role(user.role):
                raise AuthenticationError("Invalid administrator credentials.")

            verified = verify_password_bcrypt(password, user.password_hash)
            if not verified:
                cred = sess.get(UserCredentialORM, user.user_id)
                if cred is not None:
                    candidate_hash = _hash_password(password, cred.salt)
                    verified = hmac.compare_digest(candidate_hash, cred.password_hash)

            if not verified:
                raise AuthenticationError("Invalid administrator password.")

            token, expires_at = _sign_admin_token(user.user_id, user.username)
            return {
                "token": token,
                "expires_at": expires_at,
                "user": {
                    "user_id": user.user_id,
                    "username": user.username,
                    "full_name": user.full_name,
                    "email": user.email,
                    "role": "ADMIN",
                },
            }

    def verify_admin_token(self, token: str | None) -> dict[str, Any] | None:
        """Validate HMAC-signed admin token signature, expiry, and active admin role."""
        if not token or "." not in token:
            return None
        try:
            b64, sig = token.strip().split(".", 1)
            expected_sig = hmac.new(_auth_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(sig, expected_sig):
                return None
            padded = b64 + "=" * (-len(b64) % 4)
            data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
            if int(data.get("exp", 0)) < int(datetime.now(timezone.utc).timestamp()):
                return None
            uid = int(data["uid"])
        except Exception:
            return None

        with self.store.session() as sess:
            user = sess.get(UserORM, uid)
            if user is None or not is_admin_role(user.role):
                return None
            return {
                "user_id": user.user_id,
                "username": user.username,
                "full_name": user.full_name,
                "email": user.email,
                "role": "ADMIN",
            }

    def get_admin_activity_feed(self, limit: int = 40) -> dict[str, Any]:
        """Aggregate recent bookings, AI recommendations, driver feedback, and occupancy updates."""
        with self._lock, self.store.session() as sess:
            self._expire_stale_bookings_in_session(sess)

            events: list[dict[str, Any]] = []

            # 1. Recent reservations
            bookings = sess.scalars(
                select(BookingORM).order_by(BookingORM.id.desc()).limit(limit)
            ).all()
            fac_cache: dict[int, ParkingFacilityORM | None] = {}
            slot_cache: dict[int, ParkingSlotORM | None] = {}
            user_cache: dict[int, UserORM | None] = {}
            for b in bookings:
                if b.facility_id not in fac_cache:
                    fac_cache[b.facility_id] = sess.get(ParkingFacilityORM, b.facility_id)
                if b.slot_id not in slot_cache:
                    slot_cache[b.slot_id] = sess.get(ParkingSlotORM, b.slot_id)
                if b.user_id not in user_cache:
                    user_cache[b.user_id] = sess.get(UserORM, b.user_id)
                fac = fac_cache[b.facility_id]
                slot = slot_cache[b.slot_id]
                usr = user_cache[b.user_id]
                events.append(
                    {
                        "id": f"booking:{b.booking_id}",
                        "category": "reservation",
                        "timestamp": b.updated_at or b.created_at,
                        "title": f"{b.booking_id} · {b.booking_status}",
                        "detail": (
                            f"{usr.full_name if usr else 'Driver'} booked "
                            f"Slot {slot.slot_number if slot else b.slot_id} at "
                            f"{fac.name if fac else 'Managed Lot'} "
                            f"({b.vehicle_type.upper()} {b.vehicle_number}, ₹{b.estimated_fee:.2f})"
                        ),
                        "severity": (
                            "warning"
                            if b.booking_status in ("CANCELLED", "EXPIRED")
                            else "success" if b.booking_status == "CHECKED_IN" else "info"
                        ),
                    }
                )

            # 2. Recent AI recommendations + feedback
            recs = sess.scalars(
                select(RecommendationORM).order_by(RecommendationORM.rec_id.desc()).limit(limit)
            ).all()
            lot_cache: dict[int, ParkingLotORM | None] = {}
            for r in recs:
                if r.recommended_lot_id not in lot_cache:
                    lot_cache[r.recommended_lot_id] = sess.get(ParkingLotORM, r.recommended_lot_id)
                lot = lot_cache[r.recommended_lot_id]
                fb = sess.scalar(select(FeedbackORM).where(FeedbackORM.rec_id == r.rec_id))
                fb_note = (
                    f" · Feedback: {fb.rating}/5 ({'Accepted' if fb.accepted else 'Declined'})"
                    if fb is not None
                    else ""
                )
                events.append(
                    {
                        "id": f"rec:{r.rec_id}",
                        "category": "recommendation",
                        "timestamp": r.created_at,
                        "title": (
                            f"AI Recommendation #{r.rec_id} · {r.vehicle_type.upper()} "
                            f"({r.destination_area})"
                        ),
                        "detail": (
                            f"Recommended {lot.name if lot else f'Lot #{r.recommended_lot_id}'} "
                            f"with score {r.score:.2f} (Predicted demand: {r.predicted_demand})"
                            f"{fb_note}"
                        ),
                        "severity": "warning" if r.predicted_demand == "High" else "info",
                    }
                )
                if fb is not None:
                    comment_suffix = f': "{fb.comment}"' if fb.comment else ""
                    events.append(
                        {
                            "id": f"feedback:{fb.feedback_id}",
                            "category": "feedback",
                            "timestamp": fb.created_at,
                            "title": f"Driver Feedback ({fb.rating}/5 Stars)",
                            "detail": (
                                f"Recommendation #{fb.rec_id} marked "
                                f"{'Accepted' if fb.accepted else 'Not Accepted'}"
                                f"{comment_suffix}"
                            ),
                            "severity": "success" if fb.accepted else "warning",
                        }
                    )

            # 3. Recent lot occupancy changes
            occ_logs = sess.scalars(
                select(OccupancyLogORM).order_by(OccupancyLogORM.log_id.desc()).limit(limit)
            ).all()
            for log in occ_logs:
                if log.lot_id not in lot_cache:
                    lot_cache[log.lot_id] = sess.get(ParkingLotORM, log.lot_id)
                lot = lot_cache[log.lot_id]
                pct = round(log.occupancy_rate * 100.0, 1)
                events.append(
                    {
                        "id": f"occ:{log.log_id}",
                        "category": "occupancy",
                        "timestamp": log.timestamp,
                        "title": f"Occupancy Update · {lot.name if lot else f'Lot #{log.lot_id}'}",
                        "detail": (
                            f"{log.occupied_slots}"
                            f"{f'/{lot.total_slots}' if lot else ''} slots occupied ({pct}%)"
                        ),
                        "severity": "warning" if pct >= 85 else "info",
                    }
                )

            events.sort(key=lambda item: str(item["timestamp"]), reverse=True)
            return {
                "events": events[:limit],
                "counts": {
                    "reservations": len(bookings),
                    "recommendations": len(recs),
                    "occupancy_logs": len(occ_logs),
                },
            }
