"""Membership roles. Cumulative: viewer < agent < manager < admin < owner (api-contract.md)."""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    VIEWER = "viewer"
    AGENT = "agent"
    MANAGER = "manager"
    ADMIN = "admin"
    OWNER = "owner"

    @property
    def rank(self) -> int:
        return _RANK[self]

    def at_least(self, other: Role) -> bool:
        return self.rank >= other.rank


_RANK = {r: i for i, r in enumerate(Role)}

ROLE_VALUES = tuple(r.value for r in Role)


def can_assign(actor: Role, target: Role) -> bool:
    """Owners can grant any role; admins up to admin; nobody else manages members."""
    if actor is Role.OWNER:
        return True
    return actor is Role.ADMIN and target is not Role.OWNER


def can_manage(actor: Role, member: Role) -> bool:
    """Whether `actor` may change or remove a member who currently has role `member`."""
    return can_assign(actor, member)
