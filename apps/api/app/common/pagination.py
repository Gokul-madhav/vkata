"""Keyset pagination: `?limit=&cursor=` → `{items, next_cursor}` (api-contract.md).

The cursor encodes (created_at, id) of the last item; lists are ordered by that pair."""

from __future__ import annotations

import base64
import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import Query
from pydantic import BaseModel
from sqlalchemy import Select, and_, or_
from sqlalchemy.orm import InstrumentedAttribute

from app.core.errors import AppError


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None = None


class PageParams(BaseModel):
    limit: int
    cursor: str | None


def page_params(
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
) -> PageParams:
    return PageParams(limit=limit, cursor=cursor)


def encode_cursor(created_at: datetime, entity_id: uuid.UUID) -> str:
    raw = f"{created_at.isoformat()}|{entity_id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        ts, eid = raw.split("|", 1)
        return datetime.fromisoformat(ts), uuid.UUID(eid)
    except (ValueError, UnicodeDecodeError) as e:
        raise AppError("invalid_cursor", "The cursor is invalid", 400) from e


def apply_keyset[*Ts](
    stmt: Select[*Ts],
    params: PageParams,
    created_col: InstrumentedAttribute[datetime],
    id_col: InstrumentedAttribute[uuid.UUID],
    *,
    descending: bool = False,
) -> Select[*Ts]:
    """Order by (created_at, id) and fetch limit + 1 rows to know whether more exist."""
    if params.cursor:
        ts, eid = decode_cursor(params.cursor)
        if descending:
            cond = or_(created_col < ts, and_(created_col == ts, id_col < eid))
        else:
            cond = or_(created_col > ts, and_(created_col == ts, id_col > eid))
        stmt = stmt.where(cond)
    order = (created_col.desc(), id_col.desc()) if descending else (created_col, id_col)
    return stmt.order_by(*order).limit(params.limit + 1)


def split_page[R](rows: list[R], params: PageParams, key: Any) -> tuple[list[R], str | None]:
    """`key(row)` returns (created_at, id). Returns (page rows, next cursor)."""
    if len(rows) <= params.limit:
        return rows, None
    rows = rows[: params.limit]
    created_at, entity_id = key(rows[-1])
    return rows, encode_cursor(created_at, entity_id)
