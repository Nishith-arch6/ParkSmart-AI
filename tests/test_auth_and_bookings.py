"""End-to-end tests for JWT+bcrypt registration, login, logout, profile, bookings, and RBAC."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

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


def test_full_user_signup_login_profile_logout_and_bookings_flow(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("PARKSMART_ADMIN_PASSWORD", "OpsAdmin!2026")
    cfg_path = _write_temp_config(tmp_path)
    api = create_app(cfg_path)
    client = TestClient(api)

    # 1. Reject invalid registration payloads (weak password / invalid phone / mismatch)
    bad_pw = client.post(
        "/api/auth/register",
        json={
            "full_name": "Kiran Rao",
            "email": "kiran@example.com",
            "phone": "+919876543210",
            "password": "weak",
            "confirm_password": "weak",
        },
    )
    assert bad_pw.status_code in (400, 422)

    bad_phone = client.post(
        "/api/auth/register",
        json={
            "full_name": "Kiran Rao",
            "email": "kiran@example.com",
            "phone": "123",
            "password": "StrongPass!1",
            "confirm_password": "StrongPass!1",
        },
    )
    assert bad_phone.status_code in (400, 422)

    # 2. Successful new user registration
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Kiran Rao",
            "email": "Kiran.Rao@Example.com",
            "phone": "+91 98765-43210",
            "password": "StrongPass!1",
            "confirm_password": "StrongPass!1",
        },
    )
    assert reg.status_code == 201
    reg_body = reg.json()
    kiran_token = reg_body["access_token"]
    assert reg_body["user"]["role"] == "USER"
    assert reg_body["user"]["email"] == "kiran.rao@example.com"
    assert reg_body["user"]["phone"] == "+919876543210"

    # Verify password is stored hashed with bcrypt in SQLite (never plaintext)
    db_file = tmp_path / "parking.db"
    with sqlite3.connect(db_file) as conn:
        row = conn.execute(
            "SELECT password_hash FROM users WHERE email = ?",
            ("kiran.rao@example.com",),
        ).fetchone()
    assert row is not None
    assert row[0].startswith("$2")
    assert "StrongPass!1" not in row[0]

    # 3. Prevent duplicate email registration
    dup = client.post(
        "/api/auth/register",
        json={
            "full_name": "Another Kiran",
            "email": "kiran.rao@example.com",
            "phone": "+919999988888",
            "password": "StrongPass!1",
            "confirm_password": "StrongPass!1",
        },
    )
    assert dup.status_code == 409

    # 4. Protected profile & auth/me endpoints fail without token, pass with JWT
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/bookings/my-bookings").status_code == 401

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {kiran_token}"})
    assert me.status_code == 200
    assert me.json()["full_name"] == "Kiran Rao"

    prof_upd = client.put(
        "/api/users/profile",
        headers={"Authorization": f"Bearer {kiran_token}"},
        json={"full_name": "Kiran R. Rao", "phone": "+919876500000"},
    )
    assert prof_upd.status_code == 200
    assert prof_upd.json()["full_name"] == "Kiran R. Rao"

    # 5. Incorrect password login rejected with 401
    bad_login = client.post(
        "/api/auth/login",
        json={
            "email": "kiran.rao@example.com",
            "password": "WrongPassword!9",
            "remember_me": False,
        },
    )
    assert bad_login.status_code == 401

    # 6. Existing user login succeeds with remember_me=True
    good_login = client.post(
        "/api/auth/login",
        json={"email": "kiran.rao@example.com", "password": "StrongPass!1", "remember_me": True},
    )
    assert good_login.status_code == 200
    kiran_token_2 = good_login.json()["access_token"]

    # 7. Unauthenticated user attempting to book is blocked (401)
    slot = _pick_available_car_slot(client, "sqlite_lot:1")
    now = datetime.now(timezone.utc)
    entry_iso = (now + timedelta(hours=1)).isoformat(timespec="seconds")
    exit_iso = (now + timedelta(hours=3)).isoformat(timespec="seconds")

    unauth_book = client.post(
        "/api/bookings",
        json={
            "slot_id": slot["slot_id"],
            "vehicle_type": "car",
            "vehicle_number": "KA-01-MJ-1234",
            "entry_time": entry_iso,
            "exit_time": exit_iso,
        },
    )
    assert unauth_book.status_code == 401

    # 8. Authenticated booking succeeds without online payment + generates QR
    booked = client.post(
        "/api/bookings",
        headers={"Authorization": f"Bearer {kiran_token_2}"},
        json={
            "slot_id": slot["slot_id"],
            "vehicle_type": "car",
            "vehicle_number": "KA-01-MJ-1234",
            "entry_time": entry_iso,
            "exit_time": exit_iso,
        },
    )
    assert booked.status_code == 201
    bdata = booked.json()
    assert bdata["booking_status"] == "CONFIRMED"
    assert bdata["payment_status"] == "DEFERRED"
    assert (
        bdata["confirmation_notice"]
        == "Your parking slot has been successfully reserved. No online payment is required at this stage."
    )
    qr = json.loads(bdata["qr_token"])
    assert qr["ref"] == bdata["booking_id"]

    # 9. Register second user -> prevent overlapping reservation + isolate My Bookings
    reg2 = client.post(
        "/api/auth/register",
        json={
            "full_name": "Meera Iyer",
            "email": "meera@example.com",
            "phone": "+919111222333",
            "password": "MeeraPass!2",
            "confirm_password": "MeeraPass!2",
        },
    )
    assert reg2.status_code == 201
    meera_token = reg2.json()["access_token"]

    overlap = client.post(
        "/api/bookings",
        headers={"Authorization": f"Bearer {meera_token}"},
        json={
            "slot_id": slot["slot_id"],
            "vehicle_type": "car",
            "vehicle_number": "KA-02-AB-9999",
            "entry_time": (now + timedelta(hours=2)).isoformat(timespec="seconds"),
            "exit_time": (now + timedelta(hours=4)).isoformat(timespec="seconds"),
        },
    )
    assert overlap.status_code == 409

    # My Bookings isolation: Meera cannot see or cancel Kiran's booking
    meera_list = client.get(
        "/api/bookings/my-bookings", headers={"Authorization": f"Bearer {meera_token}"}
    )
    assert meera_list.status_code == 200
    assert len(meera_list.json()["bookings"]) == 0

    assert (
        client.get(
            f"/api/bookings/{bdata['booking_id']}",
            headers={"Authorization": f"Bearer {meera_token}"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/bookings/{bdata['booking_id']}/cancel",
            headers={"Authorization": f"Bearer {meera_token}"},
        ).status_code
        == 403
    )

    kiran_list = client.get(
        "/api/bookings/my-bookings", headers={"Authorization": f"Bearer {kiran_token_2}"}
    )
    assert kiran_list.status_code == 200
    assert [b["booking_id"] for b in kiran_list.json()["bookings"]] == [bdata["booking_id"]]

    # 10. Regular USER cannot access Admin endpoints (403); ADMIN can!
    assert (
        client.get(
            "/api/admin/users", headers={"Authorization": f"Bearer {kiran_token_2}"}
        ).status_code
        == 403
    )
    admin_login = client.post(
        "/api/auth/login",
        json={"email": "admin@parksmart.ai", "password": "OpsAdmin!2026", "remember_me": False},
    )
    assert admin_login.status_code == 200
    admin_token = admin_login.json()["access_token"]
    assert admin_login.json()["user"]["role"] == "ADMIN"

    admin_users = client.get("/api/admin/users", headers={"Authorization": f"Bearer {admin_token}"})
    assert admin_users.status_code == 200
    assert any(u["email"] == "kiran.rao@example.com" for u in admin_users.json()["users"])

    # 11. Unmanaged UNKNOWN facility never exposes fake slots; HELD slot rejects booking
    unknown_slots = client.get("/api/facilities/slots?place_id=quiet:mg-rest-house")
    assert unknown_slots.status_code == 404

    slot_to_hold = _pick_available_car_slot(client, "sqlite_lot:2")
    held_res = client.patch(
        f"/api/admin/slots/{slot_to_hold['slot_id']}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"status": "HELD"},
    )
    assert held_res.status_code == 200
    assert held_res.json()["status"] == "HELD"

    held_book = client.post(
        "/api/bookings",
        headers={"Authorization": f"Bearer {meera_token}"},
        json={
            "slot_id": slot_to_hold["slot_id"],
            "vehicle_type": slot_to_hold["vehicle_type"],
            "vehicle_number": "KA-02-HL-1010",
            "entry_time": entry_iso,
            "exit_time": exit_iso,
        },
    )
    assert held_book.status_code == 409

    # 12. Logout revokes JWT token immediately
    logout_res = client.post(
        "/api/auth/logout", headers={"Authorization": f"Bearer {kiran_token_2}"}
    )
    assert logout_res.status_code == 200
    assert (
        client.get("/api/auth/me", headers={"Authorization": f"Bearer {kiran_token_2}"}).status_code
        == 401
    )
