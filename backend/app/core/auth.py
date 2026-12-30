"""Cryptographic Supabase JWT verification (JWKS) and server-side RBAC role resolution.

Security guarantees:
- Verifies Supabase access tokens cryptographically against the project's trusted
  JWKS endpoint (`/auth/v1/.well-known/jwks.json`) using asymmetric algorithms only
  (`ES256`, `ES384`, `RS256`, `EdDSA` — strictly rejecting `none` and `HS256`).
- Validates `iss`, `aud`, `exp`, `nbf`, and non-empty `sub` claims.
- Caches JWKS public keys with configurable TTL and handles signing-key rotation
  safely via a rate-limited refresh on unknown `kid`.
- NEVER trusts browser-editable `user_metadata` for authorization decisions.
- Resolves authoritative roles strictly from server-controlled `user_roles` records
  or server-controlled JWT `app_metadata.role`. Denies by default if unassigned.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import threading
import time
from typing import Any

import httpx
import jwt
from jwt.algorithms import ECAlgorithm, OKPAlgorithm, RSAAlgorithm

from app.core.config import Settings
from app.persistence.database import DatabaseManager, parse_db_datetime

_ALLOWED_ASYMMETRIC_ALGS = frozenset({"ES256", "ES384", "RS256", "EdDSA"})
_ROTATION_REFRESH_COOLDOWN_SECONDS = 15.0


class JWTVerificationError(Exception):
    """Safe authentication error hiding internal JWT/JWKS details."""

    def __init__(self, message: str = "Invalid or expired authentication token.") -> None:
        self.message = message
        super().__init__(message)


class UserRole(str, Enum):
    """Authoritative server-side RBAC roles."""

    STUDENT = "student"
    TEACHER = "teacher"
    GUARDIAN = "guardian"
    ADMINISTRATOR = "administrator"


@dataclass(frozen=True)
class VerifiedJWTClaims:
    """Verified claims extracted strictly from a cryptographically verified Supabase JWT."""

    subject: str
    email: str | None
    app_metadata_role: UserRole | None
    issuer: str
    expires_at: int


def _jwk_to_public_key(jwk: dict[str, Any]) -> Any | None:
    """Convert a JWK dict into a cryptographic public key object for PyJWT."""
    kty = jwk.get("kty")
    try:
        if kty == "EC":
            return ECAlgorithm.from_jwk(jwk)
        if kty == "RSA":
            return RSAAlgorithm.from_jwk(jwk)
        if kty == "OKP":
            return OKPAlgorithm.from_jwk(jwk)
    except Exception:
        return None
    return None


def _extract_trusted_app_metadata_role(payload: dict[str, Any]) -> UserRole | None:
    """Extract role ONLY from server-controlled `app_metadata` (NEVER `user_metadata`)."""
    app_meta = payload.get("app_metadata")
    if not isinstance(app_meta, dict):
        return None
    raw_role = app_meta.get("role")
    if not isinstance(raw_role, str):
        return None
    normalized = raw_role.strip().lower()
    if normalized == "admin":
        normalized = "administrator"
    try:
        return UserRole(normalized)
    except ValueError:
        return None


class SupabaseJWTVerifier:
    """Thread-safe, caching asymmetric JWKS verifier for Supabase Auth access tokens."""

    def __init__(
        self,
        *,
        jwks_url: str,
        issuer: str,
        audience: str = "authenticated",
        cache_ttl_seconds: int = 600,
        timeout_seconds: float = 10.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._jwks_url = jwks_url
        self._issuer = issuer.rstrip("/")
        self._audience = audience
        self._cache_ttl = float(cache_ttl_seconds)
        self._timeout = float(timeout_seconds)
        self._http_client = http_client

        self._lock = threading.Lock()
        self._keys_by_kid: dict[str, tuple[Any, str | None]] = {}
        self._cache_expires_at: float = 0.0
        self._last_refresh_at: float = 0.0

    @classmethod
    def from_settings(cls, app_settings: Settings) -> "SupabaseJWTVerifier | None":
        if not app_settings.has_supabase_jwt_config:
            return None
        jwks_url = app_settings.supabase_jwks_url
        issuer = app_settings.supabase_issuer
        if not jwks_url or not issuer:
            return None
        return cls(
            jwks_url=jwks_url,
            issuer=issuer,
            audience=app_settings.SUPABASE_JWT_AUDIENCE,
            cache_ttl_seconds=app_settings.SUPABASE_JWKS_CACHE_TTL_SECONDS,
            timeout_seconds=app_settings.SUPABASE_JWKS_TIMEOUT_SECONDS,
        )

    def _fetch_jwks(self) -> dict[str, tuple[Any, str | None]]:
        try:
            if self._http_client is not None:
                resp = self._http_client.get(self._jwks_url)
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    resp = client.get(self._jwks_url)
            if resp.status_code != 200:
                raise JWTVerificationError("Unable to verify token signing keys.")
            data = resp.json()
        except JWTVerificationError:
            raise
        except Exception as exc:
            raise JWTVerificationError("Unable to verify token signing keys.") from exc

        raw_keys = data.get("keys")
        if not isinstance(raw_keys, list) or not raw_keys:
            raise JWTVerificationError("No trusted signing keys available.")

        parsed: dict[str, tuple[Any, str | None]] = {}
        for jwk in raw_keys:
            if not isinstance(jwk, dict):
                continue
            kid = jwk.get("kid")
            if not isinstance(kid, str) or not kid.strip():
                continue
            pub_key = _jwk_to_public_key(jwk)
            if pub_key is not None:
                alg = jwk.get("alg") if isinstance(jwk.get("alg"), str) else None
                parsed[kid] = (pub_key, alg)

        if not parsed:
            raise JWTVerificationError("No usable public signing keys found.")
        return parsed

    def _get_signing_key(self, kid: str) -> tuple[Any, str | None]:
        now = time.monotonic()
        with self._lock:
            if now < self._cache_expires_at and kid in self._keys_by_kid:
                return self._keys_by_kid[kid]

            # Refresh if cache expired, empty, or unknown kid (key rotation) past cooldown
            should_refresh = (
                not self._keys_by_kid
                or now >= self._cache_expires_at
                or (now - self._last_refresh_at) >= _ROTATION_REFRESH_COOLDOWN_SECONDS
            )
            if should_refresh:
                fresh = self._fetch_jwks()
                self._keys_by_kid = fresh
                self._last_refresh_at = now
                self._cache_expires_at = now + self._cache_ttl

            key_entry = self._keys_by_kid.get(kid)
            if key_entry is None:
                raise JWTVerificationError("Token signing key is not recognized.")
            return key_entry

    def verify_token(self, token: str) -> VerifiedJWTClaims:
        """Cryptographically verify a Supabase JWT and return strictly validated claims."""
        cleaned = (token or "").strip()
        if not cleaned or cleaned.count(".") != 2:
            raise JWTVerificationError("Malformed authentication token.")

        try:
            header = jwt.get_unverified_header(cleaned)
        except jwt.InvalidTokenError as exc:
            raise JWTVerificationError("Malformed authentication token header.") from exc

        alg = header.get("alg")
        kid = header.get("kid")
        if not isinstance(alg, str) or alg not in _ALLOWED_ASYMMETRIC_ALGS:
            raise JWTVerificationError("Unsupported token signing algorithm.")
        if not isinstance(kid, str) or not kid.strip():
            raise JWTVerificationError("Token is missing signing key identifier.")

        public_key, jwk_alg = self._get_signing_key(kid)
        if jwk_alg is not None and jwk_alg != alg:
            raise JWTVerificationError("Token signing algorithm does not match signing key.")

        try:
            payload = jwt.decode(
                cleaned,
                key=public_key,
                algorithms=[alg],
                audience=self._audience,
                issuer=self._issuer,
                options={
                    "require": ["exp", "sub", "iss", "aud"],
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_nbf": True,
                    "verify_iss": True,
                    "verify_aud": True,
                },
            )
        except jwt.ExpiredSignatureError as exc:
            raise JWTVerificationError("Authentication token has expired.") from exc
        except jwt.InvalidTokenError as exc:
            raise JWTVerificationError("Invalid authentication token.") from exc

        sub = payload.get("sub")
        if not isinstance(sub, str) or not sub.strip():
            raise JWTVerificationError("Token subject claim is missing.")

        email_raw = payload.get("email")
        email = email_raw.strip() if isinstance(email_raw, str) and email_raw.strip() else None

        return VerifiedJWTClaims(
            subject=sub.strip(),
            email=email,
            app_metadata_role=_extract_trusted_app_metadata_role(payload),
            issuer=str(payload["iss"]),
            expires_at=int(payload["exp"]),
        )


class UserRoleRepository:
    """Server-controlled user role repository (works on both SQLite and PostgreSQL)."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def get_role(self, user_id: str) -> UserRole | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT role FROM user_roles WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            return None
        try:
            return UserRole(str(row["role"]))
        except ValueError:
            return None

    def assign_initial_public_role(
        self,
        user_id: str,
        role: UserRole,
        *,
        now: datetime | None = None,
    ) -> UserRole:
        """Assign initial self-selected student/teacher role once; strictly forbids administrator."""
        if role == UserRole.ADMINISTRATOR:
            raise PermissionError("Administrator role cannot be self-assigned.")
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            existing = conn.execute(
                "SELECT role FROM user_roles WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if existing is not None:
                existing_role = UserRole(str(existing["role"]))
                if existing_role == role:
                    return existing_role
                raise PermissionError(
                    "Role is already assigned and cannot be self-changed. Contact an administrator."
                )
            conn.execute(
                """
                INSERT INTO user_roles (user_id, role, assigned_by, assigned_at)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, role.value, "self_onboarding", ts.isoformat()),
            )
        return role

    def set_role_as_admin(
        self,
        user_id: str,
        role: UserRole,
        *,
        assigned_by: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Assign or update any user's role strictly via an authorized administrator."""
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            existing = conn.execute(
                "SELECT user_id FROM user_roles WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO user_roles (user_id, role, assigned_by, assigned_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (user_id, role.value, assigned_by, ts.isoformat()),
                )
            else:
                conn.execute(
                    """
                    UPDATE user_roles
                    SET role = ?, assigned_by = ?, assigned_at = ?
                    WHERE user_id = ?
                    """,
                    (role.value, assigned_by, ts.isoformat(), user_id),
                )
        return {
            "user_id": user_id,
            "role": role.value,
            "assigned_by": assigned_by,
            "assigned_at": ts,
        }

    def list_roles(self) -> list[dict[str, Any]]:
        with self._db.read_connection() as conn:
            rows = conn.execute(
                "SELECT user_id, role, assigned_by, assigned_at FROM user_roles ORDER BY assigned_at DESC, user_id ASC"
            ).fetchall()
        return [
            {
                "user_id": row["user_id"],
                "role": row["role"],
                "assigned_by": row["assigned_by"],
                "assigned_at": parse_db_datetime(row["assigned_at"]),
            }
            for row in rows
        ]
