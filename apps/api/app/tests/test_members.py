"""Invitations (create, preview, accept, expire, revoke), role rules, org endpoints and audit."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.modules.members.roles import Role
from app.tests.conftest import PASSWORD, Factory, MemoryEmailSender

pytestmark = pytest.mark.usefixtures("clean")


async def invite(
    client: httpx.AsyncClient,
    factory: Factory,
    owner: object,
    org: object,
    email: str,
    role: str = "manager",
) -> httpx.Response:
    return await client.post(
        "/api/v1/orgs/current/invitations",
        json={"email": email, "role": role},
        headers=factory.headers(owner, org),  # type: ignore[arg-type]
    )


async def test_invitation_happy_path(
    client: httpx.AsyncClient, factory: Factory, outbox: MemoryEmailSender
) -> None:
    owner = await factory.user()
    org = await factory.org(owner, "Greenleaf")
    r = await invite(client, factory, owner, org, "Ravi@Example.com")
    assert r.status_code == 201 and r.json()["status"] == "pending"
    token = outbox.link_token("ravi@example.com")

    preview = await client.post("/api/v1/invitations/preview", json={"token": token})
    assert preview.status_code == 200
    assert preview.json() | {"expires_at": None} == {
        "organization_name": "Greenleaf", "email": "ravi@example.com", "role": "manager",
        "status": "pending", "expires_at": None,
    }  # fmt: skip

    # The invitee registers (gets their own org) and then accepts.
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "ravi@example.com",
            "password": PASSWORD,
            "full_name": "Ravi",
            "organization_name": "Ravi Co",
        },
    )
    auth = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    acc = await client.post("/api/v1/invitations/accept", json={"token": token}, headers=auth)
    assert acc.status_code == 200, acc.text
    assert acc.json()["role"] == "manager"

    me = (await client.get("/api/v1/auth/me", headers=auth)).json()
    assert sorted((m["organization_name"], m["role"]) for m in me["memberships"]) == [
        ("Greenleaf", "manager"),
        ("Ravi Co", "owner"),
    ]
    assert me["user"]["email_verified"] is True  # the invite link proved the inbox
    again = await client.post("/api/v1/invitations/accept", json={"token": token}, headers=auth)
    assert again.status_code == 409 and again.json()["error"]["code"] == "invitation_accepted"
    pending = await client.get(
        "/api/v1/orgs/current/invitations", headers=factory.headers(owner, org)
    )
    assert pending.json()["items"] == []


async def test_invitation_must_match_email(
    client: httpx.AsyncClient, factory: Factory, outbox: MemoryEmailSender
) -> None:
    owner = await factory.user()
    org = await factory.org(owner)
    await invite(client, factory, owner, org, "ravi@example.com")
    stranger = await factory.user("someone@example.com")
    r = await client.post(
        "/api/v1/invitations/accept",
        json={"token": outbox.link_token("ravi@example.com")},
        headers=factory.headers(stranger),
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "invitation_email_mismatch"


async def test_expired_revoked_and_reissued_invitations(
    client: httpx.AsyncClient, factory: Factory, outbox: MemoryEmailSender, engine: AsyncEngine
) -> None:
    owner = await factory.user()
    org = await factory.org(owner)
    invitee = await factory.user("ravi@example.com")

    first = await invite(client, factory, owner, org, "ravi@example.com")
    t1 = outbox.link_token("ravi@example.com")
    second = await invite(client, factory, owner, org, "ravi@example.com", "agent")
    t2 = outbox.link_token("ravi@example.com")
    assert first.json()["id"] != second.json()["id"]
    # Re-inviting revoked the first link.
    r = await client.post(
        "/api/v1/invitations/accept", json={"token": t1}, headers=factory.headers(invitee)
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "invitation_revoked"

    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE invitations SET expires_at = :t WHERE id = :i"),
            {"t": datetime.now(UTC) - timedelta(minutes=1), "i": second.json()["id"]},
        )
    r = await client.post(
        "/api/v1/invitations/accept", json={"token": t2}, headers=factory.headers(invitee)
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "invitation_expired"

    third = await invite(client, factory, owner, org, "ravi@example.com")
    t3 = outbox.link_token("ravi@example.com")
    h = factory.headers(owner, org)
    assert (
        await client.delete(f"/api/v1/orgs/current/invitations/{third.json()['id']}", headers=h)
    ).status_code == 204
    r = await client.post(
        "/api/v1/invitations/accept", json={"token": t3}, headers=factory.headers(invitee)
    )
    assert r.status_code == 409

    bogus = await client.post("/api/v1/invitations/preview", json={"token": "x" * 43})
    assert bogus.status_code == 404


async def test_invitation_rules(client: httpx.AsyncClient, factory: Factory) -> None:
    owner = await factory.user()
    org = await factory.org(owner)
    admin, _ = await factory.user_in(org, Role.ADMIN)
    member, _ = await factory.user_in(org, Role.VIEWER)

    dup = await invite(client, factory, owner, org, member.email)
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "already_member"
    owner_invite = await invite(client, factory, admin, org, "boss@example.com", "owner")
    assert owner_invite.status_code == 403
    assert (
        await invite(client, factory, owner, org, "boss@example.com", "owner")
    ).status_code == 201

    unverified = await factory.user(verified=False)
    org2 = await factory.org(unverified)
    r = await invite(client, factory, unverified, org2, "x@example.com")
    assert r.status_code == 403 and r.json()["error"]["code"] == "email_not_verified"


async def test_member_role_rules(client: httpx.AsyncClient, factory: Factory) -> None:
    owner = await factory.user()
    org = await factory.org(owner)
    admin, admin_id = await factory.user_in(org, Role.ADMIN)
    _, viewer_id = await factory.user_in(org, Role.VIEWER)
    members = (
        await client.get("/api/v1/orgs/current/members", headers=factory.headers(owner, org))
    ).json()
    owner_id = next(m["id"] for m in members["items"] if m["role"] == "owner")
    ha, ho = factory.headers(admin, org), factory.headers(owner, org)

    async def patch(h: dict[str, str], member: object, role: str) -> httpx.Response:
        return await client.patch(
            f"/api/v1/orgs/current/members/{member}", json={"role": role}, headers=h
        )

    assert (await patch(ha, viewer_id, "manager")).json()["role"] == "manager"
    assert (await patch(ha, viewer_id, "owner")).status_code == 403  # admins can't grant owner
    assert (await patch(ha, owner_id, "viewer")).status_code == 403  # nor touch an owner
    own = await patch(ha, admin_id, "owner")
    assert own.status_code == 403 and own.json()["error"]["code"] == "cannot_change_own_role"
    assert (
        await client.delete(f"/api/v1/orgs/current/members/{owner_id}", headers=ha)
    ).status_code == 403
    last = await client.delete(f"/api/v1/orgs/current/members/{owner_id}", headers=ho)
    assert last.status_code == 409 and last.json()["error"]["code"] == "last_owner"

    # Ownership transfer: promote, then the old owner can leave.
    assert (await patch(ho, admin_id, "owner")).json()["role"] == "owner"
    assert (
        await client.delete(f"/api/v1/orgs/current/members/{owner_id}", headers=ho)
    ).status_code == 204
    assert (
        await client.get("/api/v1/orgs/current", headers=ho)
    ).status_code == 404  # no longer a member
    assert (
        await client.delete(f"/api/v1/orgs/current/members/{viewer_id}", headers=ha)
    ).status_code == 204


async def test_org_create_update_and_audit(client: httpx.AsyncClient, factory: Factory) -> None:
    user = await factory.user()
    created = await client.post(
        "/api/v1/orgs", json={"name": "Skyline Realty"}, headers=factory.headers(user)
    )
    assert created.status_code == 201 and created.json()["timezone"] == "Asia/Kolkata"
    org = created.json()["id"]
    h = factory.headers(user, org)
    bad = await client.patch("/api/v1/orgs/current", json={"timezone": "Mars/Base"}, headers=h)
    assert bad.status_code == 422
    upd = await client.patch(
        "/api/v1/orgs/current", json={"name": "Skyline", "timezone": "Asia/Dubai"}, headers=h
    )
    assert upd.json()["name"] == "Skyline"

    await client.post(
        "/api/v1/orgs/current/invitations", json={"email": "ravi@example.com"}, headers=h,
    )  # fmt: skip
    logs = (await client.get("/api/v1/audit-logs", headers=h)).json()["items"]
    assert [entry["action"] for entry in logs] == [
        "invitation.created",
        "org.updated",
        "org.created",
    ]
    inv_log = logs[0]
    assert inv_log["after"] == {"email": "r***@example.com", "role": "viewer"}
    assert inv_log["request_id"] and inv_log["actor_user_id"] == str(user.id)
    assert logs[1]["before"] == {"name": "Skyline Realty", "timezone": "Asia/Kolkata"}

    page1 = (await client.get("/api/v1/audit-logs?limit=2", headers=h)).json()
    assert len(page1["items"]) == 2 and page1["next_cursor"]
    page2 = (
        await client.get(f"/api/v1/audit-logs?limit=2&cursor={page1['next_cursor']}", headers=h)
    ).json()
    assert [e["action"] for e in page2["items"]] == ["org.created"] and page2["next_cursor"] is None


async def test_an_invited_person_does_not_get_a_business_of_their_own(
    client: httpx.AsyncClient, factory: Factory, outbox: MemoryEmailSender
) -> None:
    owner = await factory.user()
    org = await factory.org(owner, "Greenleaf")
    await invite(client, factory, owner, org, "ravi@example.com")
    token = outbox.link_token("ravi@example.com")
    person = {"email": "ravi@example.com", "password": PASSWORD, "full_name": "Ravi"}
    url = "/api/v1/auth/register"

    r = await client.post(url, json=person)  # neither a business nor an invitation
    assert r.status_code == 422 and r.json()["error"]["code"] == "organization_name_needed"
    other = {**person, "email": "someone@example.com", "invite_token": token}
    r = await client.post(url, json=other)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invitation_email_mismatch"

    r = await client.post(url, json={**person, "invite_token": token})
    assert r.status_code == 201, r.text
    auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
    r = await client.post("/api/v1/invitations/accept", json={"token": token}, headers=auth)
    assert r.status_code == 200, r.text
    me = (await client.get("/api/v1/auth/me", headers=auth)).json()
    assert [m["organization_name"] for m in me["memberships"]] == ["Greenleaf"]
