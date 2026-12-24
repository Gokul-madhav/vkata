"""The migrations and the SQLAlchemy models must describe the same schema, and every tenant
table must have Row Level Security forced (data-model.md section 6)."""

from __future__ import annotations

from typing import Any

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.database import models  # noqa: F401  (registers every table)
from app.database.base import Base

# Global by design: ids only, read by the tenant-less dispatcher (ADR 0007).
GLOBAL_WITH_ORG_ID = {
    "dispatch_registry",
    "call_slots",
    "analysis_queue",
    "delivery_queue",
    "instant_routes",  # public page / intake key -> org (migration 0011)
    "booking_links",  # public booking address -> org (migration 0023)
    "inbound_routes",  # dialled number -> org (migration 0012)
    "payment_routes",  # Razorpay order id -> org, for webhooks (migration 0015)
}
# Global tables that are reached through membership checks (data-model.md 6.6).
GLOBAL = {"organizations", "users", "organization_members", "invitations", "refresh_tokens"}


def _ignore_noise(diff: Any) -> bool:
    """Keep real differences; drop ones autogenerate reports for things models can't express."""
    kind = diff[0] if isinstance(diff, tuple) else diff[0][0]
    return kind not in ("remove_table",) or diff[1].name != "alembic_version"


async def test_models_match_migrations(engine: AsyncEngine) -> None:
    def compare(sync_conn: Any) -> list[Any]:
        ctx = MigrationContext.configure(
            sync_conn, opts={"compare_type": True, "compare_server_default": False}
        )
        return [d for d in compare_metadata(ctx, Base.metadata) if _ignore_noise(d)]

    async with engine.connect() as conn:
        diffs = await conn.run_sync(compare)
    assert diffs == [], "\n".join(map(str, diffs))


async def test_every_tenant_table_forces_rls(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity "
                    "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relkind = 'r' AND EXISTS ("
                    "  SELECT 1 FROM information_schema.columns col "
                    "  WHERE col.table_name = c.relname AND col.column_name = 'organization_id')"
                )
            )
        ).all()
    tenant = {name for name, *_ in rows} - GLOBAL_WITH_ORG_ID - GLOBAL
    assert {"contacts", "campaigns", "calls", "suppression_list"} <= tenant
    unprotected = [name for name, rls, force in rows if name in tenant and not (rls and force)]
    assert unprotected == []
