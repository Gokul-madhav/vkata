"""Auth flows against real Postgres (as app_user, so RLS applies) and Redis."""

from __future__ import annotations

from http.cookies import SimpleCookie

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.security import password_problems
from app.modules.auth.models import RefreshToken
from app.tests.conftest import PASSWORD, Factory, MemoryEmailSender

pytestmark = pytest.mark.usefixtures("clean")

REG = {
    "email": "Priya@Example.com",
    "password": PASSWORD,
    "full_name": "Priya Rao",
    "organization_name": "Greenleaf Homes",
}


def refresh_cookie(resp: httpx.Response) -> str | None:
    """The vk_refresh value from Set-Cookie ('' when the response clears it)."""
    for header in resp.headers.get_list("set-cookie"):
        jar: SimpleCookie = SimpleCookie()
        jar.load(header)
        if "vk_refresh" in jar:
            return jar["vk_refresh"].value
    return None


async def post_refresh(client: httpx.AsyncClient, cookie: str) -> httpx.Response:
    client.cookies.clear()
    return await client.post("/api/v1/auth/refresh", headers={"Cookie": f"vk_refresh={cookie}"})


async def register(client: httpx.AsyncClient, **over: str) -> httpx.Response:
    client.cookies.clear()
    return await client.post("/api/v1/auth/register", json=REG | over)


def bearer(resp: httpx.Response) -> dict[str, str]:
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def test_register_creates_user_org_owner_and_sends_verification(
    client: httpx.AsyncClient, outbox: MemoryEmailSender
) -> None:
    r = await register(client)
    assert r.status_code == 201, r.text
    assert r.json()["token_type"] == "bearer" and r.json()["expires_in"] == 900
    set_cookie = r.headers["set-cookie"].lower()
    assert "httponly" in set_cookie and "samesite=strict" in set_cookie
    assert "path=/api/v1/auth" in set_cookie
    assert refresh_cookie(r)

    me = (await client.get("/api/v1/auth/me", headers=bearer(r))).json()
    assert me["user"]["email"] == "priya@example.com"  # normalised
    assert me["user"]["email_verified"] is False
    assert [(m["organization_name"], m["role"]) for m in me["memberships"]] == [
        ("Greenleaf Homes", "owner")
    ]
    assert outbox.sent[-1].to == "priya@example.com"
    assert "/verify-email#token=" in outbox.sent[-1].text


async def test_register_rejects_duplicate_email_and_weak_password(
    client: httpx.AsyncClient,
) -> None:
    assert (await register(client)).status_code == 201
    dup = await register(client, email="PRIYA@example.com")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "email_taken"
    weak = await register(client, email="new@example.com", password="short")
    assert weak.status_code == 422 and weak.json()["error"]["code"] == "weak_password"


def test_password_policy() -> None:
    assert password_problems(PASSWORD) == []
    assert password_problems("password123")  # common
    assert password_problems("aaaaaaaaaaaa")  # too simple
    assert password_problems("priya-secret-99", "priya@example.com")  # contains email
    assert password_problems("x" * 129)


async def test_verify_email_is_single_purpose_and_idempotent(
    client: httpx.AsyncClient, outbox: MemoryEmailSender
) -> None:
    r = await register(client)
    token = outbox.link_token("priya@example.com")
    # A verification token is not an access token, and vice versa.
    assert (
        await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    ).status_code == 401
    bad = await client.post(
        "/api/v1/auth/verify-email", json={"token": r.json()["access_token"]}, headers=bearer(r)
    )
    assert bad.status_code == 400

    assert (
        await client.post("/api/v1/auth/verify-email", json={"token": token}, headers=bearer(r))
    ).status_code == 204
    assert (await client.get("/api/v1/auth/me", headers=bearer(r))).json()["user"]["email_verified"]
    assert (
        await client.post("/api/v1/auth/verify-email", json={"token": token}, headers=bearer(r))
    ).status_code == 204


async def test_only_the_accounts_own_user_can_confirm_its_email(
    client: httpx.AsyncClient, factory: Factory, outbox: MemoryEmailSender
) -> None:
    r = await register(client)  # somebody typed an address that is not theirs
    body = {"token": outbox.link_token("priya@example.com")}
    url = "/api/v1/auth/verify-email"
    client.cookies.clear()
    assert (await client.post(url, json=body)).status_code == 401  # the address's owner clicks
    other = await factory.user("other@example.com")
    no = await client.post(url, json=body, headers=factory.headers(other))
    assert no.status_code == 403 and no.json()["error"]["code"] == "link_for_another_account"
    me = (await client.get("/api/v1/auth/me", headers=bearer(r))).json()
    assert me["user"]["email_verified"] is False


async def test_login_success_and_generic_failure(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    user = await factory.user("asha@example.com")
    ok = await client.post(
        "/api/v1/auth/login", json={"email": "ASHA@example.com", "password": PASSWORD}
    )
    assert ok.status_code == 200 and refresh_cookie(ok)
    assert (await client.get("/api/v1/auth/me", headers=bearer(ok))).json()["user"]["id"] == str(
        user.id
    )

    wrong = await client.post(
        "/api/v1/auth/login", json={"email": "asha@example.com", "password": "nope-nope-nope"}
    )
    unknown = await client.post(
        "/api/v1/auth/login", json={"email": "ghost@example.com", "password": PASSWORD}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]


async def test_login_rate_limited_per_email(client: httpx.AsyncClient, factory: Factory) -> None:
    await factory.user("asha@example.com")
    body = {"email": "asha@example.com", "password": "wrong-password-1"}
    codes = [(await client.post("/api/v1/auth/login", json=body)).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    last = await client.post(
        "/api/v1/auth/login", json={"email": "asha@example.com", "password": PASSWORD}
    )
    assert last.status_code == 429  # even the right password waits out the window
    assert int(last.headers["Retry-After"]) > 0
    assert last.json()["error"]["code"] == "rate_limited"


async def test_forgot_password_rate_limited_and_never_enumerates(
    client: httpx.AsyncClient, factory: Factory, outbox: MemoryEmailSender
) -> None:
    await factory.user("asha@example.com")
    known = await client.post("/api/v1/auth/forgot-password", json={"email": "asha@example.com"})
    unknown = await client.post("/api/v1/auth/forgot-password", json={"email": "ghost@example.com"})
    assert known.status_code == unknown.status_code == 204
    assert [m.to for m in outbox.sent] == ["asha@example.com"]
    codes = [
        (
            await client.post("/api/v1/auth/forgot-password", json={"email": "asha@example.com"})
        ).status_code
        for _ in range(3)
    ]
    assert codes == [204, 204, 429]


async def test_refresh_rotates_and_detects_reuse(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    await factory.user("asha@example.com")
    login = await client.post(
        "/api/v1/auth/login", json={"email": "asha@example.com", "password": PASSWORD}
    )
    first = refresh_cookie(login)
    assert first

    r1 = await post_refresh(client, first)
    assert r1.status_code == 200
    second = refresh_cookie(r1)
    assert second and second != first
    assert (await client.get("/api/v1/auth/me", headers=bearer(r1))).status_code == 200

    # The old token is replayed (e.g. it was stolen): the whole family dies.
    replay = await post_refresh(client, first)
    assert replay.status_code == 401 and replay.json()["error"]["code"] == "session_expired"
    assert refresh_cookie(replay) == ""  # cookie cleared
    assert (await post_refresh(client, second)).status_code == 401

    async with AsyncSession(engine) as s:
        rows = (await s.execute(select(RefreshToken))).scalars().all()
        assert rows and all(r.revoked_at is not None for r in rows)
        actions = (
            (await s.execute(text("SELECT action FROM audit_logs ORDER BY created_at")))
            .scalars()
            .all()
        )
        assert "auth.refresh_reuse_detected" in actions


async def test_logout_revokes_family(client: httpx.AsyncClient, factory: Factory) -> None:
    await factory.user("asha@example.com")
    login = await client.post(
        "/api/v1/auth/login", json={"email": "asha@example.com", "password": PASSWORD}
    )
    cookie = refresh_cookie(login)
    assert cookie
    client.cookies.clear()
    out = await client.post("/api/v1/auth/logout", headers={"Cookie": f"vk_refresh={cookie}"})
    assert out.status_code == 204 and refresh_cookie(out) == ""
    assert (await post_refresh(client, cookie)).status_code == 401
    # Logging out without any cookie is still fine.
    client.cookies.clear()
    assert (await client.post("/api/v1/auth/logout")).status_code == 204


async def test_reset_password_flow(
    client: httpx.AsyncClient, factory: Factory, outbox: MemoryEmailSender
) -> None:
    await factory.user("asha@example.com")
    login = await client.post(
        "/api/v1/auth/login", json={"email": "asha@example.com", "password": PASSWORD}
    )
    old_refresh = refresh_cookie(login)
    assert old_refresh
    await client.post("/api/v1/auth/forgot-password", json={"email": "asha@example.com"})
    token = outbox.link_token("asha@example.com")

    weak = await client.post(
        "/api/v1/auth/reset-password", json={"token": token, "password": "short"}
    )
    assert weak.status_code == 422
    new_pw = "Another-long-passphrase-7"
    ok = await client.post("/api/v1/auth/reset-password", json={"token": token, "password": new_pw})
    assert ok.status_code == 204
    # Single use: the same link no longer works.
    again = await client.post(
        "/api/v1/auth/reset-password", json={"token": token, "password": new_pw + "x"}
    )
    assert again.status_code == 400 and again.json()["error"]["code"] == "invalid_or_expired_link"
    # Every device is signed out: old refresh and old access tokens are dead.
    assert (await post_refresh(client, old_refresh)).status_code == 401
    assert (await client.get("/api/v1/auth/me", headers=bearer(login))).status_code == 401
    # Old password fails, new one works.
    old = await client.post(
        "/api/v1/auth/login", json={"email": "asha@example.com", "password": PASSWORD}
    )
    assert old.status_code == 401
    new = await client.post(
        "/api/v1/auth/login", json={"email": "asha@example.com", "password": new_pw}
    )
    assert new.status_code == 200


async def test_resend_verification_rate_limited(
    client: httpx.AsyncClient, factory: Factory, outbox: MemoryEmailSender
) -> None:
    user = await factory.user(verified=False)
    codes = [
        (
            await client.post("/api/v1/auth/resend-verification", headers=factory.headers(user))
        ).status_code
        for _ in range(4)
    ]
    assert codes == [204, 204, 204, 429]
    assert len(outbox.sent) == 3


async def test_me_requires_a_valid_token(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    r = await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_token"
