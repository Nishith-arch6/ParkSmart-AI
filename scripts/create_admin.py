"""CLI utility to create or promote a ParkSmart AI administrator account securely."""

from __future__ import annotations

import argparse
import getpass
import re
import uuid
from datetime import datetime, timezone

from backend.auth_service import (
    AuthService,
    hash_password_bcrypt,
    validate_email,
    validate_password_strength,
    validate_phone,
)
from backend.orm import SQLAlchemyStore, UserORM
from modules.config import DEFAULT_CONFIG_PATH, load_config


def main() -> None:
    parser = argparse.ArgumentParser(description="Create or promote a ParkSmart AI ADMIN user.")
    parser.add_argument("--email", required=True, help="Administrator email address")
    parser.add_argument("--name", default="Operations Admin", help="Full name")
    parser.add_argument("--phone", default="+919800000000", help="Mobile number")
    parser.add_argument("--password", default="", help="Password (prompts securely if omitted)")
    args = parser.parse_args()

    email = validate_email(args.email)
    phone = validate_phone(args.phone)
    password = args.password or getpass.getpass("Admin password: ")
    validate_password_strength(password)

    cfg = load_config(DEFAULT_CONFIG_PATH)
    store = SQLAlchemyStore(cfg.database.path)
    AuthService(store)

    from sqlalchemy import select

    pw_hash = hash_password_bcrypt(password)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    with store.session() as sess:
        existing = sess.scalar(select(UserORM).where(UserORM.email == email))
        if existing is not None:
            existing.full_name = args.name.strip() or existing.full_name
            existing.phone = phone
            existing.password_hash = pw_hash
            existing.role = "ADMIN"
            print(f"Updated existing user '{email}' with ADMIN role.")
        else:
            local_part = re.sub(r"[^a-z0-9_]", "_", email.split("@", 1)[0])[:20] or "admin"
            sess.add(
                UserORM(
                    username=f"{local_part}_{uuid.uuid4().hex[:6]}",
                    full_name=args.name.strip(),
                    email=email,
                    phone=phone,
                    password_hash=pw_hash,
                    role="ADMIN",
                    created_at=now_iso,
                )
            )
            print(f"Created ADMIN user '{email}'.")


if __name__ == "__main__":
    main()
