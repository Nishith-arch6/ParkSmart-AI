"""JWT + bcrypt authentication, user registration, profile management, and role control."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from sqlalchemy import or_, select

from backend.orm import RevokedTokenORM, SQLAlchemyStore, UserCredentialORM, UserORM

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_REGEX = re.compile(r"^\+?[0-9]{10,15}$")
SPECIAL_CHAR_REGEX = re.compile(r"[^A-Za-z0-9]")

VALID_ROLES: frozenset[str] = frozenset({"USER", "ADMIN"})


class AuthValidationError(ValueError):
    """Raised when registration or profile input fails validation."""


class DuplicateEmailError(Exception):
    """Raised when registering an email that already exists."""


class InvalidCredentialsError(Exception):
    """Raised when login credentials or password verification fails."""


def normalize_role(raw: str | None) -> str:
    """Normalize role labels ('driver' -> 'USER', 'admin' -> 'ADMIN')."""
    cleaned = (raw or "USER").strip().upper()
    if cleaned == "DRIVER":
        return "USER"
    if cleaned in VALID_ROLES:
        return cleaned
    return "USER"


def is_admin_role(raw: str | None) -> bool:
    """Return True if role represents an administrator."""
    return normalize_role(raw) == "ADMIN"


def _jwt_secret() -> str:
    return (
        os.getenv("PARKSMART_JWT_SECRET")
        or os.getenv("PARKSMART_ADMIN_SECRET")
        or "parksmart-ai-jwt-signing-secret-2026-prod-ready"
    )


def hash_password_bcrypt(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password_bcrypt(password: str, hashed: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not hashed or not hashed.startswith("$2"):
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def validate_email(email: str) -> str:
    """Normalize and validate email format."""
    cleaned = email.strip().lower()
    if not cleaned or not EMAIL_REGEX.match(cleaned):
        raise AuthValidationError("Please enter a valid email address.")
    return cleaned


def validate_phone(phone: str) -> str:
    """Normalize and validate mobile number (10-15 digits, optional leading '+')."""
    compact = re.sub(r"[\s\-()]+", "", phone.strip())
    if not compact or not PHONE_REGEX.match(compact):
        raise AuthValidationError(
            "Enter a valid mobile number (10-15 digits, optional country code e.g. +919876543210)."
        )
    return compact


def validate_password_strength(password: str) -> None:
    """Enforce secure password rules (>=8 chars, upper, lower, digit, special char)."""
    if len(password) < 8:
        raise AuthValidationError("Password must be at least 8 characters long.")
    if not any(c.isupper() for c in password):
        raise AuthValidationError("Password must include at least one uppercase letter.")
    if not any(c.islower() for c in password):
        raise AuthValidationError("Password must include at least one lowercase letter.")
    if not any(c.isdigit() for c in password):
        raise AuthValidationError("Password must include at least one number.")
    if not SPECIAL_CHAR_REGEX.search(password):
        raise AuthValidationError("Password must include at least one special character.")


def _serialize_user(user: UserORM) -> dict[str, Any]:
    role = normalize_role(user.role)
    return {
        "id": user.user_id,
        "user_id": user.user_id,
        "username": user.username,
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone or "",
        "role": role,
        "created_at": user.created_at,
    }


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AuthService:
    """Handles user signup, login, JWT lifecycle, logout revocation, and profile management."""

    def __init__(self, store: SQLAlchemyStore) -> None:
        self.store = store

    def _issue_jwt(self, user: UserORM, *, remember_me: bool = False) -> tuple[str, str]:
        ttl = timedelta(days=7) if remember_me else timedelta(hours=12)
        exp_dt = datetime.now(timezone.utc) + ttl
        jti = uuid.uuid4().hex
        payload = {
            "sub": str(user.user_id),
            "email": user.email,
            "role": normalize_role(user.role),
            "jti": jti,
            "iat": int(datetime.now(timezone.utc).timestamp()),
            "exp": int(exp_dt.timestamp()),
        }
        token = jwt.encode(payload, _jwt_secret(), algorithm="HS256")
        return str(token), exp_dt.isoformat(timespec="seconds")

    def register_user(
        self,
        *,
        full_name: str,
        email: str,
        phone: str,
        password: str,
        confirm_password: str,
    ) -> dict[str, Any]:
        """Validate, hash password with bcrypt, persist new USER, and issue JWT."""
        clean_name = full_name.strip()
        if len(clean_name) < 2:
            raise AuthValidationError("Full name must be at least 2 characters.")
        clean_email = validate_email(email)
        clean_phone = validate_phone(phone)
        if password != confirm_password:
            raise AuthValidationError("Password and confirm password do not match.")
        validate_password_strength(password)

        pw_hash = hash_password_bcrypt(password)
        now_iso = _now_iso()

        with self.store.session() as sess:
            existing = sess.scalar(select(UserORM).where(UserORM.email == clean_email))
            if existing is not None:
                raise DuplicateEmailError(
                    "An account with this email address is already registered."
                )

            local_part = re.sub(r"[^a-z0-9_]", "_", clean_email.split("@", 1)[0])[:20] or "user"
            username = f"{local_part}_{uuid.uuid4().hex[:6]}"
            user = UserORM(
                username=username,
                full_name=clean_name,
                email=clean_email,
                phone=clean_phone,
                password_hash=pw_hash,
                role="USER",
                created_at=now_iso,
            )
            sess.add(user)
            sess.flush()

            token, expires_at = self._issue_jwt(user, remember_me=False)
            return {
                "access_token": token,
                "token_type": "bearer",
                "expires_at": expires_at,
                "user": _serialize_user(user),
            }

    def login_user(
        self,
        *,
        email: str,
        password: str,
        remember_me: bool = False,
    ) -> dict[str, Any]:
        """Authenticate user by email (or username) and bcrypt password hash."""
        ident = email.strip().lower()
        if not ident or not password:
            raise InvalidCredentialsError("Email address and password are required.")

        with self.store.session() as sess:
            user = sess.scalar(
                select(UserORM).where(or_(UserORM.email == ident, UserORM.username == ident))
            )
            if user is None:
                raise InvalidCredentialsError("Invalid email address or password.")

            verified = verify_password_bcrypt(password, user.password_hash)

            # Support seamless migration if an existing admin row used UserCredentialORM PBKDF2 hash
            if not verified and not user.password_hash:
                cred = sess.get(UserCredentialORM, user.user_id)
                if cred is not None:
                    dk = hashlib.pbkdf2_hmac(
                        "sha256",
                        password.encode("utf-8"),
                        cred.salt.encode("utf-8"),
                        120_000,
                    ).hex()
                    if hmac.compare_digest(dk, cred.password_hash):
                        verified = True
                        user.password_hash = hash_password_bcrypt(password)
                        sess.flush()

            if not verified:
                raise InvalidCredentialsError("Invalid email address or password.")

            token, expires_at = self._issue_jwt(user, remember_me=remember_me)
            return {
                "access_token": token,
                "token_type": "bearer",
                "expires_at": expires_at,
                "user": _serialize_user(user),
            }

    def logout_token(self, token: str | None) -> None:
        """Revoke a JWT token ID so it cannot be reused after logout."""
        if not token:
            return
        try:
            decoded = jwt.decode(
                token,
                _jwt_secret(),
                algorithms=["HS256"],
                options={"verify_exp": False},
            )
            jti = str(decoded.get("jti", "")).strip()
            exp_ts = int(decoded.get("exp", 0))
            if not jti:
                return
            exp_iso = datetime.fromtimestamp(exp_ts, tz=timezone.utc).isoformat(timespec="seconds")
        except Exception:
            return

        with self.store.session() as sess:
            if sess.get(RevokedTokenORM, jti) is None:
                sess.add(RevokedTokenORM(jti=jti, expires_at=exp_iso))

    def verify_jwt(self, token: str | None) -> dict[str, Any] | None:
        """Validate JWT signature, expiry, revocation status, and return live user profile."""
        if not token:
            return None
        try:
            decoded = jwt.decode(token.strip(), _jwt_secret(), algorithms=["HS256"])
            uid = int(decoded["sub"])
            jti = str(decoded.get("jti", "")).strip()
        except Exception:
            return None

        with self.store.session() as sess:
            if jti and sess.get(RevokedTokenORM, jti) is not None:
                return None
            user = sess.get(UserORM, uid)
            if user is None:
                return None
            return _serialize_user(user)

    def get_profile(self, user_id: int) -> dict[str, Any]:
        """Fetch authenticated user profile."""
        with self.store.session() as sess:
            user = sess.get(UserORM, user_id)
            if user is None:
                raise InvalidCredentialsError("Authenticated user no longer exists.")
            return _serialize_user(user)

    def update_profile(
        self,
        *,
        user_id: int,
        full_name: str,
        phone: str,
        current_password: str | None = None,
        new_password: str | None = None,
    ) -> dict[str, Any]:
        """Update user full_name, mobile number, and optionally password."""
        clean_name = full_name.strip()
        if len(clean_name) < 2:
            raise AuthValidationError("Full name must be at least 2 characters.")
        clean_phone = validate_phone(phone)

        with self.store.session() as sess:
            user = sess.get(UserORM, user_id)
            if user is None:
                raise InvalidCredentialsError("User account not found.")

            user.full_name = clean_name
            user.phone = clean_phone

            if new_password is not None and new_password != "":
                if not current_password:
                    raise AuthValidationError("Enter your current password to set a new password.")
                if not verify_password_bcrypt(current_password, user.password_hash):
                    raise InvalidCredentialsError("Current password is incorrect.")
                validate_password_strength(new_password)
                user.password_hash = hash_password_bcrypt(new_password)

            sess.flush()
            return _serialize_user(user)

    def request_password_reset(self, email: str) -> dict[str, str]:
        """Validate email format and return safe, non-enumerating recovery guidance."""
        validate_email(email)
        return {
            "message": (
                "If an account exists for that email address, contact your ParkSmart AI "
                "administrator to issue a verified password reset."
            )
        }

    def list_all_users(self) -> list[dict[str, Any]]:
        """Admin: list all registered accounts with role metadata."""
        with self.store.session() as sess:
            rows = sess.scalars(select(UserORM).order_by(UserORM.user_id.asc())).all()
            return [_serialize_user(u) for u in rows]

    def update_user_role(
        self, *, target_user_id: int, new_role: str, actor_user_id: int
    ) -> dict[str, Any]:
        """Admin: update a user's role ('USER' | 'ADMIN'), preventing self-demotion."""
        normalized = normalize_role(new_role)
        if new_role.strip().upper() not in ("USER", "ADMIN", "DRIVER"):
            raise AuthValidationError("Role must be USER or ADMIN.")
        if target_user_id == actor_user_id and normalized != "ADMIN":
            raise AuthValidationError("You cannot remove your own ADMIN role while signed in.")

        with self.store.session() as sess:
            user = sess.get(UserORM, target_user_id)
            if user is None:
                raise AuthValidationError(f"User {target_user_id} not found.")
            user.role = normalized
            sess.flush()
            return _serialize_user(user)
