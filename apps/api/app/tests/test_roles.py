"""Role matrix: every org-scoped endpoint x every role → allowed or 403."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import httpx
import pytest

from app.modules.members.roles import Role, can_assign, can_manage
from app.tests.conftest import Factory

pytestmark = pytest.mark.usefixtures("clean")


@dataclass(frozen=True)
class Case:
    method: str
    path: str  # {member} / {invitation} are filled per test
    minimum: Role
    body: dict[str, Any] | None = None


CASES = [
    Case("GET", "/api/v1/orgs/current", Role.VIEWER),
    Case("PATCH", "/api/v1/orgs/current", Role.ADMIN, {"name": "Renamed"}),
    Case("GET", "/api/v1/orgs/current/members", Role.VIEWER),
    Case("PATCH", "/api/v1/orgs/current/members/{member}", Role.ADMIN, {"role": "agent"}),
    Case("DELETE", "/api/v1/orgs/current/members/{member}", Role.ADMIN),
    Case(
        "POST",
        "/api/v1/orgs/current/invitations",
        Role.ADMIN,
        {"email": "new@example.com", "role": "viewer"},
    ),
    Case("GET", "/api/v1/orgs/current/invitations", Role.ADMIN),
    Case("DELETE", "/api/v1/orgs/current/invitations/{invitation}", Role.ADMIN),
    Case("GET", "/api/v1/audit-logs", Role.ADMIN),
]


@pytest.mark.parametrize("role", list(Role), ids=lambda r: r.value)
@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c.method} {c.path}")
async def test_role_matrix(
    client: httpx.AsyncClient, factory: Factory, case: Case, role: Role
) -> None:
    owner = await factory.user()
    org = await factory.org(owner)
    actor = owner if role is Role.OWNER else (await factory.user_in(org, role))[0]
    _, target = await factory.user_in(org, Role.VIEWER)
    inv = await client.post(
        "/api/v1/orgs/current/invitations",
        json={"email": f"{uuid.uuid4().hex[:8]}@example.com"},
        headers=factory.headers(owner, org),
    )
    assert inv.status_code == 201, inv.text

    path = case.path.format(member=target, invitation=inv.json()["id"])
    r = await client.request(case.method, path, json=case.body, headers=factory.headers(actor, org))
    if role.at_least(case.minimum):
        assert r.status_code < 300, (role, r.status_code, r.text)
    else:
        assert r.status_code == 403, (role, r.status_code, r.text)
        assert r.json()["error"]["code"] == "insufficient_role"


ID = "00000000-0000-4000-8000-000000000001"
# What each role must not do outside the member pages above (the web app hides these too).
CLOSED = [
    ("POST", "/billing/credits/order", Role.ADMIN),
    ("POST", "/billing/addons/order", Role.ADMIN),
    ("POST", "/billing/plan/order", Role.ADMIN),
    ("GET", "/billing/payments", Role.ADMIN),
    ("PUT", "/compliance/profile", Role.ADMIN),
    ("POST", "/phone-numbers", Role.ADMIN),
    ("DELETE", f"/agents/{ID}", Role.ADMIN),
    ("POST", "/agents", Role.MANAGER),
    ("POST", "/agent-builder/build", Role.MANAGER),
    ("POST", f"/agents/{ID}/publish", Role.MANAGER),
    ("POST", f"/agents/{ID}/test/chat", Role.MANAGER),
    ("POST", "/campaigns", Role.MANAGER),
    ("POST", f"/campaigns/{ID}/start", Role.MANAGER),
    ("POST", "/contacts", Role.MANAGER),
    ("POST", "/contact-imports", Role.MANAGER),
    ("GET", f"/contact-imports/{ID}/errors.csv", Role.MANAGER),
    ("GET", "/analysis/dataset", Role.MANAGER),
    ("GET", f"/calls/{ID}/recordings/{ID}/url", Role.MANAGER),
    ("POST", "/calls/test", Role.MANAGER),
    ("PATCH", f"/followups/{ID}", Role.AGENT),
    ("POST", "/calendar/appointments", Role.AGENT),
]


async def test_lower_roles_are_refused(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await factory.org(await factory.user())
    headers = {
        role: factory.headers((await factory.user_in(org, role))[0], org)
        for role in (Role.VIEWER, Role.AGENT, Role.MANAGER)
    }
    for method, path, minimum in CLOSED:
        for role, h in headers.items():
            if role.at_least(minimum):
                continue
            r = await client.request(method, f"/api/v1{path}", headers=h)
            assert r.status_code == 403, (role, method, path, r.status_code, r.text)
            assert r.json()["error"]["code"] == "insufficient_role"


def test_role_order_and_assignment_rules() -> None:
    assert [r.value for r in sorted(Role, key=lambda r: r.rank)] == [
        "viewer", "agent", "manager", "admin", "owner",
    ]  # fmt: skip
    assert can_assign(Role.OWNER, Role.OWNER)
    assert can_assign(Role.ADMIN, Role.ADMIN) and not can_assign(Role.ADMIN, Role.OWNER)
    assert not can_assign(Role.MANAGER, Role.VIEWER)
    assert not can_manage(Role.ADMIN, Role.OWNER) and can_manage(Role.OWNER, Role.OWNER)
