"""Comprehensive tests for parking slot management, reservations, concurrency, expiry, RBAC, and QR."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import create_app
from data.generate_data import generate_datasets
from modules.config import (
    AppConfig,
    ConstraintsConfig,
    DatabaseConfig,
    DataConfig,
    DemandConfig,
    DemandThresholds,
    ScoringConfig,
    load_config,
)


def _write_temp_config(tmp_path: Path) -> Path:
    parking_csv = tmp_path / "parking_data.csv"
    history_csv = tmp_path / "historical_occupancy.csv"
    db_path = tmp_path / "parking.db"

    cfg = AppConfig(
        scoring=ScoringConfig(
            weights={
                "distance": 0.30,
                "price": 0.25,
                "availability": 0.20,
                "vehicle_match": 0.15,
                "demand_risk": 0.10,
            },
            top_k=5,
        ),
        constraints=ConstraintsConfig(max_distance_m=1500, max_price_per_hour=200),
        demand=DemandConfig(
            thresholds=DemandThresholds(low_max=0.40, medium_max=0.75),
            model_path=tmp_path / "missing_model.pkl",
            meta_path=tmp_path / "missing_meta.json",
        ),
        data=DataConfig(
            seed=42,
            n_lots=4,
            history_days=7,
            parking_csv_path=parking_csv,
            history_csv_path=history_csv,
        ),
        database=DatabaseConfig(path=db_path),
        base_dir=tmp_path,
    )
    p_df, h_df = generate_datasets(cfg)
    p_df.to_csv(parking_csv, index=False)
    h_df.to_csv(history_csv, index=False)

    yaml_path = tmp_path / "settings.yaml"
    yaml_path.write_text(
        f"""
scoring:
  weights:
    distance: 0.30
    price: 0.25
    availability: 0.20
    vehicle_match: 0.15
    demand_risk: 0.10
  top_k: 5
constraints:
  max_distance_m: 1500
  max_price_per_hour: 200
demand:
  thresholds:
    low_max: 0.40
    medium_max: 0.75
  model_path: { (tmp_path / "missing_model.pkl").as_posix() }
  meta_path: { (tmp_path / "missing_meta.json").as_posix() }
data:
  seed: 42
  n_lots: 4
  history_days: 7
  parking_csv_path: { parking_csv.as_posix() }
  history_csv_path: { history_csv.as_posix() }
database:
  path: { db_path.as_posix() }
""",
        encoding="utf-8",
    )
    load_config(yaml_path)
    return yaml_path


def _pick_available_car_slot(client: TestClient, place_id: str = "sqlite_lot:1") -> dict:
    slots_resp = client.get(f"/api/facilities/slots?place_id={place_id}")
    assert slots_resp.status_code == 200
    slots = slots_resp.json()["slots"]
    return next(s for s in slots if s["status"] == "AVAILABLE" and s["vehicle_type"] == "car")


def test_reservation_without_payment_qr_and_map_availability_update(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    api = create_app(_write_temp_config(tmp_path))
    client = TestClient(api)

    slot = _pick_available_car_slot(client, "sqlite_lot:1")
    now = datetime.now(timezone.utc)
    entry_iso = (now + timedelta(hours=1)).isoformat(timespec="seconds")
    exit_iso = (now + timedelta(hours=3)).isoformat(timespec="seconds")

    res = client.post(
        "/api/reservations",
        headers={"X-User-Id": "1"},
        json={
            "slot_id": slot["slot_id"],
            "vehicle_type": "car",
            "vehicle_number": "KA-01-MJ-4021",
            "entry_time": entry_iso,
            "exit_time": exit_iso,
        },
    )
    assert res.status_code == 201
    booking = res.json()
    assert booking["booking_status"] == "CONFIRMED"
    assert booking["payment_status"] == "DEFERRED"
    assert (
        booking["confirmation_notice"]
        == "Your parking slot has been successfully reserved. No online payment is required at this stage."
    )

    # QR payload contains verifiable signature & booking reference
    qr = json.loads(booking["qr_token"])
    assert qr["ref"] == booking["booking_id"]
    assert qr["slot"] == slot["slot_number"]
    assert len(qr["sig"]) == 16

    # My Bookings lists the new reservation
    my_resp = client.get("/api/reservations/my", headers={"X-User-Id": "1"})
    assert my_resp.status_code == 200
    assert any(b["booking_id"] == booking["booking_id"] for b in my_resp.json()["bookings"])

    # Map discovery reflects reserved slot in facility without marking entire facility full
    with patch(
        "backend.places_discovery._query_osm_overpass_parking",
        side_effect=RuntimeError("offline"),
    ):
        disc = client.post(
            "/api/bengaluru/discover",
            json={"locality_id": "mg-road", "radius_m": 3000},
        )
    assert disc.status_code == 200
    lot1 = next(f for f in disc.json()["facilities"] if f["place_id"] == "sqlite_lot:1")
    assert lot1["is_managed"] is True
    assert lot1["reserved_slots"] == 1
    assert lot1["available_slots"] > 0
    assert lot1["is_open"] is True


def test_concurrent_reservation_and_non_overlapping_windows(tmp_path: Path) -> None:
    api = create_app(_write_temp_config(tmp_path))
    client = TestClient(api)
    slot = _pick_available_car_slot(client, "sqlite_lot:1")

    now = datetime.now(timezone.utc)
    w1_in = (now + timedelta(hours=2)).isoformat(timespec="seconds")
    w1_out = (now + timedelta(hours=4)).isoformat(timespec="seconds")

    # Simulate two users concurrently racing for the exact same slot and overlapping window
    def attempt_book(user_id: int) -> tuple[int, dict]:
        c = TestClient(api)
        r = c.post(
            "/api/reservations",
            headers={"X-User-Id": str(user_id)},
            json={
                "slot_id": slot["slot_id"],
                "vehicle_type": "car",
                "vehicle_number": f"KA-01-AA-000{user_id}",
                "entry_time": w1_in,
                "exit_time": w1_out,
            },
        )
        return r.status_code, r.json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt_book, [1, 2]))

    statuses = sorted(code for code, _ in results)
    assert statuses == [201, 409]
    conflict_body = next(body for code, body in results if code == 409)
    assert (
        conflict_body["detail"]
        == "This parking slot is no longer available. Please select another slot."
    )

    # Different non-overlapping time window on the SAME slot succeeds!
    w2_in = (now + timedelta(hours=4)).isoformat(timespec="seconds")
    w2_out = (now + timedelta(hours=6)).isoformat(timespec="seconds")
    non_overlap = client.post(
        "/api/reservations",
        headers={"X-User-Id": "2"},
        json={
            "slot_id": slot["slot_id"],
            "vehicle_type": "car",
            "vehicle_number": "KA-02-BB-9999",
            "entry_time": w2_in,
            "exit_time": w2_out,
        },
    )
    assert non_overlap.status_code == 201


def test_user_admin_cancellation_rbac_checkin_checkout_and_expiry(tmp_path: Path) -> None:
    api = create_app(_write_temp_config(tmp_path))
    client = TestClient(api)
    slot = _pick_available_car_slot(client, "sqlite_lot:1")

    now = datetime.now(timezone.utc)
    # Create two non-overlapping bookings on the same slot
    b1 = client.post(
        "/api/reservations",
        headers={"X-User-Id": "1"},
        json={
            "slot_id": slot["slot_id"],
            "vehicle_type": "car",
            "vehicle_number": "KA-01-XX-1111",
            "entry_time": (now + timedelta(hours=1)).isoformat(timespec="seconds"),
            "exit_time": (now + timedelta(hours=2)).isoformat(timespec="seconds"),
        },
    ).json()

    b2 = client.post(
        "/api/reservations",
        headers={"X-User-Id": "2"},
        json={
            "slot_id": slot["slot_id"],
            "vehicle_type": "car",
            "vehicle_number": "KA-01-YY-2222",
            "entry_time": (now + timedelta(hours=3)).isoformat(timespec="seconds"),
            "exit_time": (now + timedelta(hours=5)).isoformat(timespec="seconds"),
        },
    ).json()

    # Non-owner driver cannot cancel user 1's booking
    forbidden_cancel = client.post(
        f"/api/reservations/{b1['booking_id']}/cancel",
        headers={"X-User-Id": "2", "X-User-Role": "driver"},
    )
    assert forbidden_cancel.status_code == 403

    # Driver cannot access admin endpoints
    forbidden_admin = client.get(
        "/api/admin/reservations",
        headers={"X-User-Id": "1", "X-User-Role": "driver"},
    )
    assert forbidden_admin.status_code == 403

    # User 1 cancels b1 -> b2 is STILL CONFIRMED in future, so slot stays RESERVED (blue)
    c1 = client.post(
        f"/api/reservations/{b1['booking_id']}/cancel",
        headers={"X-User-Id": "1"},
    )
    assert c1.status_code == 200
    assert c1.json()["booking_status"] == "CANCELLED"
    assert c1.json()["slot_status"] == "RESERVED"

    # Running expiry NOW must NOT prematurely release future reservation b2
    exp_now = client.post(
        "/api/admin/reservations/expire",
        headers={"X-User-Id": "3", "X-User-Role": "admin"},
    )
    assert exp_now.status_code == 200
    assert exp_now.json()["expired_count"] == 0

    # Admin checks in and checks out b2 -> slot restores to AVAILABLE
    ci = client.post(
        f"/api/admin/reservations/{b2['booking_id']}/checkin",
        headers={"X-User-Id": "3", "X-User-Role": "admin"},
    )
    assert ci.status_code == 200
    assert ci.json()["booking_status"] == "CHECKED_IN"
    assert ci.json()["slot_status"] == "OCCUPIED"

    co = client.post(
        f"/api/admin/reservations/{b2['booking_id']}/checkout",
        headers={"X-User-Id": "3", "X-User-Role": "admin"},
    )
    assert co.status_code == 200
    assert co.json()["booking_status"] == "COMPLETED"
    assert co.json()["slot_status"] == "AVAILABLE"

    # Verify past-due expiry transitions CONFIRMED booking past exit_time -> EXPIRED & restores slot
    b3 = client.post(
        "/api/reservations",
        headers={"X-User-Id": "1"},
        json={
            "slot_id": slot["slot_id"],
            "vehicle_type": "car",
            "vehicle_number": "KA-05-ZZ-3333",
            "entry_time": (now + timedelta(hours=1)).isoformat(timespec="seconds"),
            "exit_time": (now + timedelta(hours=2)).isoformat(timespec="seconds"),
        },
    ).json()
    from backend.main import state

    expired = state.reservations.expire_stale_bookings(now=now + timedelta(hours=3))
    assert b3["booking_id"] in expired
    after_slot = _pick_available_car_slot(client, "sqlite_lot:1")
    assert after_slot["status"] == "AVAILABLE"

    # Admin cancellation & stats + tariff update
    b4 = client.post(
        "/api/reservations",
        headers={"X-User-Id": "1"},
        json={
            "slot_id": slot["slot_id"],
            "vehicle_type": "car",
            "vehicle_number": "KA-05-AD-4444",
            "entry_time": (now + timedelta(hours=2)).isoformat(timespec="seconds"),
            "exit_time": (now + timedelta(hours=4)).isoformat(timespec="seconds"),
        },
    ).json()
    adm_cancel = client.post(
        f"/api/admin/reservations/{b4['booking_id']}/cancel",
        headers={"X-User-Id": "3", "X-User-Role": "admin"},
    )
    assert adm_cancel.status_code == 200
    assert adm_cancel.json()["booking_status"] == "CANCELLED"
    assert adm_cancel.json()["slot_status"] == "AVAILABLE"

    stats = client.get(
        "/api/admin/reservations/stats",
        headers={"X-User-Id": "3", "X-User-Role": "admin"},
    )
    assert stats.status_code == 200
    assert stats.json()["total_bookings"] >= 4


def test_admin_login_session_and_live_activity_feed(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PARKSMART_ADMIN_PASSWORD", "SecretPass!9")
    api = create_app(_write_temp_config(tmp_path))
    client = TestClient(api)

    # Wrong password rejected with 401
    bad_pw = client.post(
        "/api/auth/admin/login",
        json={"username": "admin_ops", "password": "wrong-password"},
    )
    assert bad_pw.status_code == 401

    # Non-admin driver account rejected with 401
    non_admin = client.post(
        "/api/auth/admin/login",
        json={"username": "driver_1", "password": "SecretPass!9"},
    )
    assert non_admin.status_code == 401

    # Valid admin login returns signed token
    login = client.post(
        "/api/auth/admin/login",
        json={"username": "admin@parksmart.ai", "password": "SecretPass!9"},
    )
    assert login.status_code == 200
    token = login.json()["token"]
    assert login.json()["user"]["role"] == "ADMIN"

    # Verify session endpoint
    sess_ok = client.get("/api/auth/admin/session", headers={"X-Admin-Token": token})
    assert sess_ok.status_code == 200
    assert sess_ok.json()["authenticated"] is True

    # Invalid token rejected on protected admin activity endpoint
    bad_tok = client.get("/api/admin/activity", headers={"X-Admin-Token": "tampered.token"})
    assert bad_tok.status_code == 401

    # Generate booking + recommendation activity, then verify admin sees it in activity feed
    slot = _pick_available_car_slot(client, "sqlite_lot:1")
    now = datetime.now(timezone.utc)
    booked = client.post(
        "/api/reservations",
        headers={"X-User-Id": "1"},
        json={
            "slot_id": slot["slot_id"],
            "vehicle_type": "car",
            "vehicle_number": "KA-01-AD-7777",
            "entry_time": (now + timedelta(hours=1)).isoformat(timespec="seconds"),
            "exit_time": (now + timedelta(hours=2)).isoformat(timespec="seconds"),
        },
    )
    assert booked.status_code == 201
    booking_id = booked.json()["booking_id"]

    rec = client.post(
        "/api/recommendations",
        json={"vehicle_type": "car", "area": "All Areas", "persist": True},
    )
    assert rec.status_code == 200

    feed = client.get("/api/admin/activity", headers={"X-Admin-Token": token})
    assert feed.status_code == 200
    body = feed.json()
    titles = [ev["title"] for ev in body["events"]]
    assert any(booking_id in t for t in titles)
    assert any("AI Recommendation" in t for t in titles)
    assert body["counts"]["reservations"] >= 1
    assert body["counts"]["recommendations"] >= 1
    assert any(ev["event"] == "recommendation_generated" for ev in body["live_events"])
