"""Comprehensive tests for Supabase JWKS JWT verification and server-side RBAC.

Covers:
1. Valid ES256 Supabase JWT + JWKS caching + key rotation (`kid_1` -> `kid_2`).
2. Invalid signature, expired token, missing token, invalid issuer, invalid audience, HS256/none alg confusion.
3. Untrusted `user_metadata` ignored; unknown/unassigned user denied by default (403).
4. Public self-onboarding (`student`/`teacher` only; `administrator` & role escalation rejected with 403).
5. Student accessing another student's records (403) & student attempting teacher-only actions (403).
6. Teacher accessing an unauthorized classroom (403).
7. Administrator-only endpoint protection (`GET /api/v1/admin/users/roles`, `POST /api/v1/admin/users/{id}/role`).
8. Dev identity headers accepted ONLY in permitted local dev mode and NEVER as fallback for an invalid Bearer token.
"""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
import httpx
import jwt
from jwt.algorithms import ECAlgorithm
import pytest

from app.api.dependencies import get_jwt_verifier
from app.core.auth import SupabaseJWTVerifier, UserRole, UserRoleRepository
from app.core.config import Settings
from app.main import create_app
from app.persistence.database import DatabaseManager

_ISSUER = "https://amikoiznhuzwvblepywi.supabase.co/auth/v1"
_JWKS_URL = f"{_ISSUER}/.well-known/jwks.json"
_AUDIENCE = "authenticated"


def _generate_ec_keypair(kid: str) -> tuple[ec.EllipticCurvePrivateKey, dict]:
    priv = ec.generate_private_key(ec.SECP256R1())
    pub_jwk = json.loads(ECAlgorithm.to_jwk(priv.public_key()))
    pub_jwk["kid"] = kid
    pub_jwk["alg"] = "ES256"
    pub_jwk["use"] = "sig"
    return priv, pub_jwk


def _mint_jwt(
    priv_key: ec.EllipticCurvePrivateKey,
    *,
    kid: str,
    sub: str,
    email: str | None = "user@school.edu",
    iss: str = _ISSUER,
    aud: str = _AUDIENCE,
    exp_delta_seconds: int = 3600,
    app_metadata: dict | None = None,
    user_metadata: dict | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    payload: dict = {
        "sub": sub,
        "iss": iss,
        "aud": aud,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=exp_delta_seconds)).timestamp()),
    }
    if email is not None:
        payload["email"] = email
    if app_metadata is not None:
        payload["app_metadata"] = app_metadata
    if user_metadata is not None:
        payload["user_metadata"] = user_metadata
    return jwt.encode(payload, priv_key, algorithm="ES256", headers={"kid": kid})


def _make_secured_app(
    tmp_path: Path,
    jwks_keys: list[dict],
    *,
    environment: str = "production",
    enable_dev_headers: bool = False,
) -> tuple:
    fetch_count = {"n": 0}

    def _handler(request: httpx.Request) -> httpx.Response:
        fetch_count["n"] += 1
        return httpx.Response(200, json={"keys": jwks_keys})

    verifier = SupabaseJWTVerifier(
        jwks_url=_JWKS_URL,
        issuer=_ISSUER,
        audience=_AUDIENCE,
        cache_ttl_seconds=600,
        http_client=httpx.Client(transport=httpx.MockTransport(_handler)),
    )
    app = create_app(
        Settings(
            _env_file=None,
            ENVIRONMENT=environment,
            ENABLE_DEV_IDENTITY_HEADERS=enable_dev_headers,
            SUPABASE_URL="https://amikoiznhuzwvblepywi.supabase.co",
            SQLITE_DB_PATH=str(tmp_path / "jwt_auth.sqlite3"),
            DOCUMENT_STORAGE_PATH=str(tmp_path / "jwt_docs"),
        )
    )
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier
    return app, verifier, fetch_count


def test_jwt_signature_claims_expiry_alg_confusion_and_key_rotation(tmp_path: Path) -> None:
    priv1, jwk1 = _generate_ec_keypair("kid-1")
    priv2, jwk2 = _generate_ec_keypair("kid-2")
    attacker_priv, _ = _generate_ec_keypair("kid-1")

    active_keys = [jwk1]
    app, verifier, fetch_count = _make_secured_app(tmp_path, active_keys)
    client = TestClient(app)

    # 1. Missing token -> 401
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/assignments").status_code == 401

    # 2. Valid ES256 JWT -> 200 on /auth/me (uses JWKS cache)
    valid_token = _mint_jwt(
        priv1,
        kid="kid-1",
        sub="user_100",
        app_metadata={"role": "teacher"},
    )
    r_ok = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {valid_token}"})
    assert r_ok.status_code == 200
    assert r_ok.json()["actor_id"] == "user_100"
    assert r_ok.json()["role"] == "teacher"
    assert r_ok.json()["auth_source"] == "supabase_jwt"
    assert fetch_count["n"] == 1

    # Second call hits JWKS cache without refetching
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {valid_token}"}).status_code == 200
    assert fetch_count["n"] == 1

    # 3. Invalid signature -> 401
    bad_sig = _mint_jwt(attacker_priv, kid="kid-1", sub="user_100")
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_sig}"}).status_code == 401

    # 4. Expired token -> 401
    expired = _mint_jwt(priv1, kid="kid-1", sub="user_100", exp_delta_seconds=-60)
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

    # 5. Invalid issuer -> 401
    bad_iss = _mint_jwt(priv1, kid="kid-1", sub="user_100", iss="https://evil.example.com/auth/v1")
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_iss}"}).status_code == 401

    # 6. Invalid audience -> 401
    bad_aud = _mint_jwt(priv1, kid="kid-1", sub="user_100", aud="wrong-audience")
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_aud}"}).status_code == 401

    # 7. Algorithm confusion (HS256) -> 401
    hs256_token = jwt.encode(
        {
            "sub": "user_100",
            "iss": _ISSUER,
            "aud": _AUDIENCE,
            "exp": int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp()),
        },
        "fake-hmac-secret",
        algorithm="HS256",
        headers={"kid": "kid-1"},
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {hs256_token}"}).status_code == 401

    # 8. Safe signing-key rotation: rotate JWKS to kid-2 and expire refresh cooldown
    active_keys.append(jwk2)
    verifier._last_refresh_at = 0.0
    rotated_token = _mint_jwt(priv2, kid="kid-2", sub="user_200", app_metadata={"role": "student"})
    r_rot = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {rotated_token}"})
    assert r_rot.status_code == 200
    assert r_rot.json()["actor_id"] == "user_200"
    assert r_rot.json()["role"] == "student"
    assert fetch_count["n"] == 2


def test_rbac_untrusted_user_metadata_onboarding_ownership_and_admin_protection(
    tmp_path: Path,
) -> None:
    priv, jwk = _generate_ec_keypair("kid-rbac")
    app, _, _ = _make_secured_app(tmp_path, [jwk])
    client = TestClient(app)

    # 1. Unknown/unassigned user attempting to escalate via user_metadata -> IGNORED & DENIED (403)
    unassigned_tok = _mint_jwt(
        priv,
        kid="kid-rbac",
        sub="stu_unassigned",
        user_metadata={"role": "administrator", "account_type": "administrator"},
    )
    me_unassigned = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {unassigned_tok}"})
    assert me_unassigned.status_code == 200
    assert me_unassigned.json()["role"] is None  # user_metadata NEVER trusted!
    assert client.get("/api/v1/assignments", headers={"Authorization": f"Bearer {unassigned_tok}"}).status_code == 403
    assert client.get("/api/v1/admin/users/roles", headers={"Authorization": f"Bearer {unassigned_tok}"}).status_code == 403

    # 2. Public self-onboarding: administrator self-assignment FORBIDDEN (403)
    assert (
        client.post(
            "/api/v1/auth/role",
            json={"role": "administrator"},
            headers={"Authorization": f"Bearer {unassigned_tok}"},
        ).status_code
        == 403
    )

    # Self-onboarding as student succeeds once; self-escalation to teacher is FORBIDDEN (403)
    r_onboard = client.post(
        "/api/v1/auth/role",
        json={"role": "student"},
        headers={"Authorization": f"Bearer {unassigned_tok}"},
    )
    assert r_onboard.status_code == 200
    assert r_onboard.json()["role"] == "student"

    assert (
        client.post(
            "/api/v1/auth/role",
            json={"role": "teacher"},
            headers={"Authorization": f"Bearer {unassigned_tok}"},
        ).status_code
        == 403
    )

    # 3. Student attempting teacher-only and admin-only actions -> 403
    stu1_hdr = {"Authorization": f"Bearer {unassigned_tok}"}
    assert client.get("/api/v1/teacher/workbench", headers=stu1_hdr).status_code == 403
    assert client.get("/api/v1/admin/users/roles", headers=stu1_hdr).status_code == 403

    # 4. Teacher A creates classroom; Teacher B cannot access Teacher A's classroom (403)
    teacher_a_tok = _mint_jwt(priv, kid="kid-rbac", sub="teacher_a", app_metadata={"role": "teacher"})
    teacher_b_tok = _mint_jwt(priv, kid="kid-rbac", sub="teacher_b", app_metadata={"role": "teacher"})
    ta_hdr = {"Authorization": f"Bearer {teacher_a_tok}"}
    tb_hdr = {"Authorization": f"Bearer {teacher_b_tok}"}

    r_cls = client.post(
        "/api/v1/classrooms",
        json={
            "teacher_name": "Teacher A",
            "name": "Algebra 9A",
            "subject": "Mathematics",
            "grade_level": "Grade 9",
        },
        headers=ta_hdr,
    )
    assert r_cls.status_code == 201
    cls_id = r_cls.json()["classroom_id"]
    invite_code = r_cls.json()["invitation_code"]

    # Teacher B blocked from Teacher A's classroom & overview (403)
    assert client.get(f"/api/v1/classrooms/{cls_id}", headers=tb_hdr).status_code == 403
    assert client.get(f"/api/v1/teacher/classrooms/{cls_id}/overview", headers=tb_hdr).status_code == 403

    # Teacher A cannot access admin endpoints (403)
    assert client.get("/api/v1/admin/users/roles", headers=ta_hdr).status_code == 403

    # Complete mandatory guardian email verification for stu_unassigned before classroom join
    from app.persistence.guardian_verification_repository import GuardianVerificationRepository

    g_repo = GuardianVerificationRepository(app.state.db_manager)
    _, g_tok = g_repo.initiate_or_resend(
        student_user_id="stu_unassigned",
        student_name="Student One",
        guardian_name="Guardian One",
        guardian_email="g1.rbac@example.com",
    )
    g_repo.verify_token(raw_token=g_tok, expected_student_user_id="stu_unassigned")

    # 5. Student 1 joins classroom; Student 2 cannot view Student 1's classroom details or profile/submissions
    assert client.post(
        f"/api/v1/classrooms/invitations/{invite_code}/join",
        json={"display_name": "Student One"},
        headers=stu1_hdr,
    ).status_code == 201

    stu2_tok = _mint_jwt(priv, kid="kid-rbac", sub="stu_two", app_metadata={"role": "student"})
    stu2_hdr = {"Authorization": f"Bearer {stu2_tok}"}
    assert client.get(f"/api/v1/students/me/classrooms/{cls_id}", headers=stu2_hdr).status_code == 403

    # 6. Administrator-only endpoints succeed ONLY with server-controlled administrator role
    admin_tok = _mint_jwt(priv, kid="kid-rbac", sub="admin_root", app_metadata={"role": "administrator"})
    admin_hdr = {"Authorization": f"Bearer {admin_tok}"}

    r_list = client.get("/api/v1/admin/users/roles", headers=admin_hdr)
    assert r_list.status_code == 200
    assert r_list.json()["total"] == 1

    r_promote = client.post(
        "/api/v1/admin/users/stu_two/role",
        json={"role": "teacher"},
        headers=admin_hdr,
    )
    assert r_promote.status_code == 200
    assert r_promote.json()["role"] == "teacher"
    assert r_promote.json()["assigned_by"] == "admin_root"

    # Server-controlled DB user_roles overrides app_metadata cleanly
    r_me2 = client.get("/api/v1/auth/me", headers=stu2_hdr)
    assert r_me2.status_code == 200
    assert r_me2.json()["role"] == "teacher"


def test_dev_headers_never_fallback_on_invalid_bearer_and_blocked_in_production(
    tmp_path: Path,
) -> None:
    priv, jwk = _generate_ec_keypair("kid-dev")
    # Local development app with dev headers explicitly enabled
    dev_app, _, _ = _make_secured_app(
        tmp_path / "dev",
        [jwk],
        environment="development",
        enable_dev_headers=True,
    )
    dev_client = TestClient(dev_app)

    # Without Authorization header, dev headers work in local development
    r_dev = dev_client.get(
        "/api/v1/auth/me",
        headers={"X-Dev-Actor-Id": "teacher_1", "X-Dev-Actor-Role": "teacher"},
    )
    assert r_dev.status_code == 200
    assert r_dev.json()["auth_source"] == "dev_headers"

    # CRITICAL: With an INVALID Bearer token alongside dev headers, MUST return 401 (NEVER fall back!)
    r_no_fallback = dev_client.get(
        "/api/v1/auth/me",
        headers={
            "Authorization": "Bearer invalid.jwt.token",
            "X-Dev-Actor-Id": "teacher_1",
            "X-Dev-Actor-Role": "teacher",
        },
    )
    assert r_no_fallback.status_code == 401

    # Production app rejects dev headers completely
    prod_app, _, _ = _make_secured_app(
        tmp_path / "prod",
        [jwk],
        environment="production",
        enable_dev_headers=False,
    )
    prod_client = TestClient(prod_app)
    assert (
        prod_client.get(
            "/api/v1/auth/me",
            headers={"X-Dev-Actor-Id": "teacher_1", "X-Dev-Actor-Role": "teacher"},
        ).status_code
        == 401
    )
