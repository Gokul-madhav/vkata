"""Firebase Authentication: ID-token checks, sign-up, linking existing accounts, phone sign-in,
and switching off vkata's own password endpoints."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import jwt
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.errors import AppError
from app.core.firebase import FirebaseVerifier
from app.tests.conftest import PASSWORD, MemoryEmailSender
from app.tests.test_auth import bearer, register

pytestmark = pytest.mark.usefixtures("clean")

PROJECT = "vakta-test"
URL = "/api/v1/auth/firebase"


def _keypair(kid_name: str) -> tuple[rsa.RSAPrivateKey, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, kid_name)])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    return key, cert.public_bytes(serialization.Encoding.PEM).decode()


KEY, CERT = _keypair("k1")
OTHER_KEY, _ = _keypair("k2")


def token(uid: str = "fb-user-1", *, key: Any = KEY, kid: str = "k1", **claims: Any) -> str:
    now = int(time.time())
    body: dict[str, Any] = {
        "iss": f"https://securetoken.google.com/{PROJECT}",
        "aud": PROJECT,
        "sub": uid,
        "iat": now - 5,
        "exp": now + 3600,
        "auth_time": now - 5,
        "firebase": {"sign_in_provider": "google.com"},
    }
    body.update(claims)
    return jwt.encode(body, key, algorithm="RS256", headers={"kid": kid})


async def certs() -> tuple[dict[str, str], int]:
    return {"k1": CERT}, 3600


@pytest.fixture
async def fbclient(app: FastAPI, client: httpx.AsyncClient) -> httpx.AsyncClient:
    app.state.firebase = FirebaseVerifier(PROJECT, fetch=certs)
    return client


async def sign_in(c: httpx.AsyncClient, tok: str, **extra: str) -> httpx.Response:
    return await c.post(URL, json={"id_token": tok, **extra})


async def test_new_google_user_signs_up_in_two_steps(
    fbclient: httpx.AsyncClient, outbox: MemoryEmailSender
) -> None:
    tok = token(email="Asha@Example.com", email_verified=True, name="Asha Rao")
    r = await sign_in(fbclient, tok)
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "signup_details_needed"
    assert err["details"]["missing"] == ["organization_name"]
    assert err["details"]["full_name"] == "Asha Rao"

    r = await sign_in(fbclient, tok, organization_name="Rao Realty")
    assert r.status_code == 200, r.text
    assert r.cookies.get("vk_refresh")
    me = (await fbclient.get("/api/v1/auth/me", headers=bearer(r))).json()
    assert me["user"]["email"] == "asha@example.com"
    assert me["user"]["email_verified"] is True  # Google proved it
    assert me["memberships"][0]["organization_name"] == "Rao Realty"
    assert outbox.sent == []  # no verification email needed

    # Next time: straight in, same account.
    r = await sign_in(fbclient, token(email="asha@example.com", email_verified=True))
    assert r.status_code == 200
    again = (await fbclient.get("/api/v1/auth/me", headers=bearer(r))).json()
    assert again["user"]["id"] == me["user"]["id"]
    # A Firebase-only account has no password that could ever match.
    r = await fbclient.post(
        "/api/v1/auth/login", json={"email": "asha@example.com", "password": "!firebase"}
    )
    assert r.status_code == 401


async def test_existing_password_account_links_only_with_a_proved_email(
    fbclient: httpx.AsyncClient,
) -> None:
    old = await register(fbclient)  # priya@example.com, a vkata password account
    old_me = (await fbclient.get("/api/v1/auth/me", headers=bearer(old))).json()
    # Firebase email + password sign-up with the same email, not yet confirmed: refused.
    r = await sign_in(
        fbclient,
        token("fb-2", email="priya@example.com", email_verified=False,
              firebase={"sign_in_provider": "password"}),
    )  # fmt: skip
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "email_unverified_existing"
    # Once Firebase has proved the email (or via Google / email link): linked, same account.
    r = await sign_in(fbclient, token("fb-2", email="priya@example.com", email_verified=True))
    assert r.status_code == 200, r.text
    me = (await fbclient.get("/api/v1/auth/me", headers=bearer(r))).json()
    assert me["user"]["id"] == old_me["user"]["id"]
    assert me["user"]["email_verified"] is True
    # Nobody had proved the email, so whoever made the account is out: password and sessions.
    assert (await fbclient.get("/api/v1/auth/me", headers=bearer(old))).status_code == 401
    r = await fbclient.post(
        "/api/v1/auth/refresh", cookies={"vk_refresh": old.cookies["vk_refresh"]}
    )
    assert r.status_code == 401
    login = {"email": "priya@example.com", "password": PASSWORD}
    assert (await fbclient.post("/api/v1/auth/login", json=login)).status_code == 401
    # A different Firebase user with the same email can't take the account over.
    r = await sign_in(fbclient, token("fb-3", email="priya@example.com", email_verified=True))
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "account_linked_elsewhere"


async def test_phone_sign_up_asks_for_an_email(
    fbclient: httpx.AsyncClient, outbox: MemoryEmailSender
) -> None:
    await register(fbclient)
    phone = token("fb-phone", phone_number="+919812345670", firebase={"sign_in_provider": "phone"})
    r = await sign_in(fbclient, phone)
    assert r.status_code == 422
    assert r.json()["error"]["details"]["missing"] == ["email", "full_name", "organization_name"]
    # Someone else's email: refused.
    r = await sign_in(
        fbclient, phone, email="priya@example.com", full_name="Ravi", organization_name="Ravi Co"
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"
    outbox.sent.clear()
    r = await sign_in(
        fbclient, phone, email="ravi@example.com", full_name="Ravi", organization_name="Ravi Co"
    )
    assert r.status_code == 200, r.text
    me = (await fbclient.get("/api/v1/auth/me", headers=bearer(r))).json()
    assert me["user"]["email"] == "ravi@example.com"
    assert me["user"]["email_verified"] is False  # we only know the phone
    assert len(outbox.sent) == 1  # vkata's own "confirm your email" mail
    # Next phone sign-in: straight in.
    r = await sign_in(fbclient, phone)
    assert r.status_code == 200


PHONE: dict[str, Any] = {"phone_number": "+919812345670", "firebase": {"sign_in_provider": "phone"}}
DETAILS = {"email": "ravi@example.com", "full_name": "Ravi", "organization_name": "Ravi Co"}


async def test_a_reset_that_first_proves_the_email_ends_the_phone_sign_in(
    fbclient: httpx.AsyncClient, outbox: MemoryEmailSender, engine: AsyncEngine
) -> None:
    attacker = await sign_in(fbclient, token("fb-phone", **PHONE), **DETAILS)
    assert attacker.status_code == 200
    fbclient.cookies.clear()
    # The real owner of the address resets the password by email.
    await fbclient.post("/api/v1/auth/forgot-password", json={"email": "ravi@example.com"})
    body = {"token": outbox.link_token("ravi@example.com"), "password": "Another-long-phrase-7"}
    assert (await fbclient.post("/api/v1/auth/reset-password", json=body)).status_code == 204
    # The phone opens nothing any more: not the old session, not a new sign-in.
    assert (await fbclient.get("/api/v1/auth/me", headers=bearer(attacker))).status_code == 401
    r = await fbclient.post(
        "/api/v1/auth/refresh", cookies={"vk_refresh": attacker.cookies["vk_refresh"]}
    )
    assert r.status_code == 401
    r = await sign_in(fbclient, token("fb-phone", **PHONE))
    assert r.status_code == 422 and r.json()["error"]["code"] == "signup_details_needed"
    r = await sign_in(fbclient, token("fb-phone", **PHONE), **DETAILS)
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"
    login = {"email": "ravi@example.com", "password": body["password"]}
    mine = await fbclient.post("/api/v1/auth/login", json=login)
    assert mine.status_code == 200
    async with engine.connect() as conn:
        noted = await conn.scalar(
            text("SELECT \"after\" FROM audit_logs WHERE action = 'auth.password_reset'")
        )
    assert noted == {"email_first_proved": True, "old_sign_in_removed": True}

    # A sign-in added after the proof stays through the next reset.
    google = token("fb-g", email="ravi@example.com", email_verified=True)
    assert (await sign_in(fbclient, google)).status_code == 200
    await fbclient.post("/api/v1/auth/forgot-password", json={"email": "ravi@example.com"})
    body["token"] = outbox.link_token("ravi@example.com")
    assert (await fbclient.post("/api/v1/auth/reset-password", json=body)).status_code == 204
    assert (await sign_in(fbclient, google)).status_code == 200


async def test_a_phone_user_who_confirms_the_email_keeps_phone_sign_in(
    fbclient: httpx.AsyncClient, outbox: MemoryEmailSender
) -> None:
    r = await sign_in(fbclient, token("fb-phone", **PHONE), **DETAILS)
    body = {"token": outbox.link_token("ravi@example.com")}
    ok = await fbclient.post("/api/v1/auth/verify-email", json=body, headers=bearer(r))
    assert ok.status_code == 204
    again = await sign_in(fbclient, token("fb-phone", **PHONE))
    assert again.status_code == 200
    me = (await fbclient.get("/api/v1/auth/me", headers=bearer(again))).json()
    assert me["user"]["email_verified"] is True
    # Somebody else with a Google account of that address does not get in beside them.
    r = await sign_in(fbclient, token("fb-9", email="ravi@example.com", email_verified=True))
    assert r.status_code == 409 and r.json()["error"]["code"] == "account_linked_elsewhere"


async def test_google_never_joins_an_unproved_phone_account(fbclient: httpx.AsyncClient) -> None:
    first = await sign_in(fbclient, token("fb-phone", **PHONE), **DETAILS)
    r = await sign_in(fbclient, token("fb-9", email="ravi@example.com", email_verified=True))
    assert r.status_code == 409  # refused: the two never share an account
    me = (await fbclient.get("/api/v1/auth/me", headers=bearer(first))).json()
    assert me["user"]["email_verified"] is False


async def test_the_first_proof_through_firebase_ends_older_sessions(
    fbclient: httpx.AsyncClient,
) -> None:
    mail: dict[str, Any] = {"email": "ravi@example.com"}
    details = {"full_name": "Ravi", "organization_name": "Ravi Co"}
    old = await sign_in(fbclient, token("fb-5", email_verified=False, **mail), **details)
    assert old.status_code == 200
    # Same Firebase account, now with the email proved (its first password no longer counts there).
    new = await sign_in(fbclient, token("fb-5", email_verified=True, **mail))
    assert new.status_code == 200
    assert (await fbclient.get("/api/v1/auth/me", headers=bearer(old))).status_code == 401
    me = await fbclient.get("/api/v1/auth/me", headers=bearer(new))
    assert me.status_code == 200 and me.json()["user"]["email_verified"] is True


@pytest.mark.parametrize(
    "bad",
    [
        lambda: token(key=OTHER_KEY),  # signed by someone else
        lambda: token(kid="nope"),  # unknown key
        lambda: token(aud="another-project"),
        lambda: token(iss="https://securetoken.google.com/another-project"),
        lambda: token(exp=int(time.time()) - 600),  # expired
        lambda: token(auth_time=int(time.time()) + 3600),  # signed in "in the future"
        lambda: token(""),  # no user id
        lambda: "not-a-token-at-all-xxxxxxxx",
    ],
)
async def test_bad_tokens_are_refused(fbclient: httpx.AsyncClient, bad: Any) -> None:
    r = await sign_in(fbclient, bad())
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "firebase_token_invalid"


async def test_hs256_token_is_refused() -> None:
    v = FirebaseVerifier(PROJECT, fetch=certs)
    forged = jwt.encode(
        {"sub": "x", "aud": PROJECT}, "secret-key-that-is-long-enough-1234", algorithm="HS256",
        headers={"kid": "k1"},
    )  # fmt: skip
    with pytest.raises(AppError):
        await v.verify(forged)


async def test_firebase_off_and_password_login_off(app: FastAPI, client: httpx.AsyncClient) -> None:
    app.state.firebase = None
    app.state.settings = app.state.settings.model_copy(update={"auth_password_login": False})
    r = await sign_in(client, token())
    assert r.status_code == 404 and r.json()["error"]["code"] == "firebase_off"
    r = await register(client)
    assert r.status_code == 410 and r.json()["error"]["code"] == "password_login_off"
    r = await client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "x"})
    assert r.status_code == 410
    r = await client.post("/api/v1/auth/forgot-password", json={"email": "a@example.com"})
    assert r.status_code == 410
