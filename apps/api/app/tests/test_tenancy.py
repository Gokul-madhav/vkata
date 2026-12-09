"""Tenant isolation: Row Level Security on raw SQL, and cross-tenant access through the API."""

from __future__ import annotations

import uuid

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.database.session import create_sessionmaker
from app.database.tenant import set_tenant
from app.modules.members.models import OrganizationMember
from app.modules.members.roles import Role
from app.tests.conftest import Factory

pytestmark = pytest.mark.usefixtures("clean")


async def two_orgs(factory: Factory) -> tuple[uuid.UUID, uuid.UUID]:
    org_a = await factory.org(await factory.user(), "A")
    org_b = await factory.org(await factory.user(), "B")
    return org_a, org_b


async def test_app_role_is_not_privileged(app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
            )
        ).one()
    assert tuple(row) == (False, False)


async def test_raw_queries_without_org_context_see_nothing(
    factory: Factory, app_engine: AsyncEngine
) -> None:
    await two_orgs(factory)
    async with app_engine.connect() as conn:
        for table in ("organization_members", "invitations", "audit_logs"):
            count = (await conn.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one()  # noqa: S608
            assert count == 0, table


async def test_org_context_limits_reads_and_writes(
    factory: Factory, app_engine: AsyncEngine
) -> None:
    org_a, org_b = await two_orgs(factory)
    intruder = await factory.user()
    maker = create_sessionmaker(app_engine)

    async with maker() as s:
        await set_tenant(s, org_id=org_a)
        rows = (await s.execute(select(OrganizationMember))).scalars().all()
        assert {r.organization_id for r in rows} == {org_a}
        # Even an explicit filter for org B returns nothing.
        other = await s.execute(
            select(OrganizationMember).where(OrganizationMember.organization_id == org_b)
        )
        assert other.scalars().all() == []
        # Context survives a commit (re-applied at the start of each transaction).
        await s.commit()
        assert len((await s.execute(select(OrganizationMember))).scalars().all()) == 1

    async with maker() as s:
        await set_tenant(s, org_id=org_a)
        s.add(OrganizationMember(organization_id=org_b, user_id=intruder.id, role="owner"))
        with pytest.raises((ProgrammingError, DBAPIError), match="row-level security"):
            await s.flush()

    async with maker() as s:
        await set_tenant(s, org_id=org_a)
        updated = await s.execute(
            text("UPDATE organization_members SET role = 'viewer' WHERE organization_id = :b"),
            {"b": org_b},
        )
        assert updated.rowcount == 0  # type: ignore[attr-defined]


async def test_audit_log_is_append_only_for_the_app(
    factory: Factory, app_engine: AsyncEngine
) -> None:
    org_a, _ = await two_orgs(factory)
    async with app_engine.connect() as conn:
        await conn.execute(
            text("SELECT set_config('app.current_org_id', :o, true)"), {"o": str(org_a)}
        )
        with pytest.raises((ProgrammingError, DBAPIError), match="permission denied"):
            await conn.execute(text("DELETE FROM audit_logs"))


async def test_user_sees_only_own_memberships_without_org(
    factory: Factory, app_engine: AsyncEngine
) -> None:
    owner = await factory.user()
    await factory.org(owner, "Mine")
    await two_orgs(factory)
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, user_id=owner.id)
        rows = (await s.execute(select(OrganizationMember))).scalars().all()
    assert [r.user_id for r in rows] == [owner.id]


async def test_cross_tenant_api_access_is_404(client: httpx.AsyncClient, factory: Factory) -> None:
    owner_a = await factory.user()
    org_a = await factory.org(owner_a, "A")
    owner_b = await factory.user()
    org_b = await factory.org(owner_b, "B")
    _, member_b = await factory.user_in(org_b, Role.VIEWER)

    # Selecting an org you don't belong to: 404, never 403 (existence is not leaked).
    r = await client.get("/api/v1/orgs/current", headers=factory.headers(owner_a, org_b))
    assert r.status_code == 404 and r.json()["error"]["code"] == "org_not_found"
    assert (
        await client.get("/api/v1/orgs/current", headers=factory.headers(owner_a, uuid.uuid4()))
    ).status_code == 404
    assert (
        await client.get(
            "/api/v1/orgs/current", headers=factory.headers(owner_a) | {"X-Org-Id": "nope"}
        )
    ).status_code == 404
    missing = await client.get("/api/v1/orgs/current", headers=factory.headers(owner_a))
    assert missing.status_code == 400 and missing.json()["error"]["code"] == "org_required"

    # A resource id from org B used inside org A: 404.
    h = factory.headers(owner_a, org_a)
    assert (
        await client.patch(
            f"/api/v1/orgs/current/members/{member_b}", json={"role": "admin"}, headers=h
        )
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/orgs/current/members/{member_b}", headers=h)
    ).status_code == 404
    # And org A's lists never contain org B's people.
    members = (await client.get("/api/v1/orgs/current/members", headers=h)).json()["items"]
    assert [m["user_id"] for m in members] == [str(owner_a.id)]
