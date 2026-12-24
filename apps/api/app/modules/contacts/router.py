"""/contacts (CRUD, tags, consent, opt-out, erasure, timeline) and /suppressions."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import or_, select

from app.api.deps import Admin, Manager, SessionDep, SettingsDep, TasksDep, Viewer
from app.common.pagination import Page, PageParams, apply_keyset, page_params, split_page
from app.common.tasks import TaskQueue, try_enqueue
from app.modules.contacts import service
from app.modules.contacts.import_files import CLEAN_FILES
from app.modules.contacts.models import ConsentRecord, Contact, ContactTag, Suppression
from app.modules.contacts.schemas import (
    ConsentCreate,
    ConsentOut,
    ConsentRevoke,
    ContactCreate,
    ContactOut,
    ContactSummary,
    ContactUpdate,
    EraseResult,
    OptOutRequest,
    OptOutResult,
    PhoneIn,
    SuppressionCreate,
    SuppressionOut,
    SuppressionRemove,
    TagCount,
    TimelineItem,
)
from app.modules.telephony.recordings import PURGE_RECORDINGS

router = APIRouter(tags=["contacts"])
_DIGITS = re.compile(r"\D+")


@router.get("/contacts", response_model=Page[ContactSummary])
async def list_contacts(
    ctx: Viewer,
    session: SessionDep,
    paging: Annotated[PageParams, Depends(page_params)],
    q: Annotated[str | None, Query(max_length=100)] = None,
    tag: Annotated[str | None, Query(max_length=50)] = None,
    status: Literal["active", "do_not_call"] | None = None,
    consent: Literal["promotional", "service", "transactional"] | None = None,
) -> Page[ContactSummary]:
    stmt = select(Contact).where(
        Contact.organization_id == ctx.organization_id, Contact.deleted_at.is_(None)
    )
    if q and q.strip():
        term = q.strip()
        digits = _DIGITS.sub("", term)
        conds = [Contact.name.ilike(f"%{_escape(term)}%", escape="\\")]
        if len(digits) >= 3:
            conds.append(Contact.phone_e164.like(f"%{digits}%"))
        stmt = stmt.where(or_(*conds))
    if tag:
        stmt = stmt.where(
            Contact.id.in_(select(ContactTag.contact_id).where(ContactTag.tag == tag.lower()))
        )
    if status:
        stmt = stmt.where(Contact.status == status)
    if consent:
        now = datetime.now(UTC)
        stmt = stmt.where(
            Contact.id.in_(
                select(ConsentRecord.contact_id).where(
                    ConsentRecord.purpose == consent,
                    ConsentRecord.revoked_at.is_(None),
                    ConsentRecord.captured_at <= now,
                    ConsentRecord.expires_at > now,
                )
            )
        )
    stmt = apply_keyset(stmt, paging, Contact.created_at, Contact.id, descending=True)
    rows = list((await session.execute(stmt)).scalars())
    page, cursor = split_page(rows, paging, lambda c: (c.created_at, c.id))
    return Page(
        items=await service.summaries(session, ctx.organization_id, page), next_cursor=cursor
    )


def _escape(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/contacts/tags", response_model=list[TagCount])
async def list_tags(ctx: Viewer, session: SessionDep) -> list[TagCount]:
    return [
        TagCount(tag=t, count=n) for t, n in await service.tag_counts(session, ctx.organization_id)
    ]


@router.post("/contacts", response_model=ContactOut, status_code=201)
async def create_contact(
    body: ContactCreate, ctx: Manager, session: SessionDep, request: Request
) -> ContactOut:
    contact = await service.create_contact(session, ctx, body, request)
    await session.commit()
    await session.refresh(contact)
    return await service.contact_out(session, contact)


@router.get("/contacts/{contact_id}", response_model=ContactOut)
async def get_contact(contact_id: uuid.UUID, ctx: Viewer, session: SessionDep) -> ContactOut:
    return await service.contact_out(session, await service.get_contact(session, ctx, contact_id))


@router.patch("/contacts/{contact_id}", response_model=ContactOut)
async def update_contact(
    contact_id: uuid.UUID, body: ContactUpdate, ctx: Manager, session: SessionDep, request: Request
) -> ContactOut:
    contact = await service.get_contact(session, ctx, contact_id, lock=True)
    await service.update_contact(session, ctx, contact, body, request)
    await session.commit()
    await session.refresh(contact)
    return await service.contact_out(session, contact)


@router.delete("/contacts/{contact_id}", status_code=204)
async def delete_contact(
    contact_id: uuid.UUID, ctx: Manager, session: SessionDep, request: Request
) -> Response:
    contact = await service.get_contact(session, ctx, contact_id, lock=True)
    await service.delete_contact(session, ctx, contact, request)
    await session.commit()
    return Response(status_code=204)


def _delete_files(tasks: TaskQueue, org_id: uuid.UUID, recordings: list[uuid.UUID]) -> None:
    """Now if the queue answers, else within the hour (worker task telephony.retention)."""
    if recordings:
        try_enqueue(tasks, PURGE_RECORDINGS, str(org_id), *map(str, recordings))
    try_enqueue(tasks, CLEAN_FILES, str(org_id))


@router.post("/contacts/{contact_id}/erase", status_code=204)
async def erase_contact(
    contact_id: uuid.UUID, ctx: Admin, session: SessionDep, tasks: TasksDep, request: Request
) -> Response:
    """DPDP erasure request: permanent. The number stays suppressed; recording files are
    deleted by a worker task."""
    contact = await service.get_contact(session, ctx, contact_id, lock=True)
    recordings = await service.erase_contact(session, ctx, contact, request)
    await session.commit()
    _delete_files(tasks, ctx.organization_id, recordings)
    return Response(status_code=204)


@router.post("/contacts/erase-by-phone", response_model=EraseResult)
async def erase_by_phone(
    body: PhoneIn, ctx: Admin, session: SessionDep, tasks: TasksDep, request: Request
) -> EraseResult:
    """A person asks to be erased and their contact is not in the list any more (deleted
    earlier, or only a lead or a call). Permanent; the number stays on the do-not-call list."""
    found, recordings = await service.erase_by_phone(session, ctx, body.phone, request)
    await session.commit()
    _delete_files(tasks, ctx.organization_id, recordings)
    return EraseResult(found=found)


@router.get("/contacts/{contact_id}/timeline", response_model=list[TimelineItem])
async def contact_timeline(
    contact_id: uuid.UUID, ctx: Viewer, session: SessionDep
) -> list[TimelineItem]:
    return await service.timeline(session, await service.get_contact(session, ctx, contact_id))


@router.post("/contacts/{contact_id}/consents", response_model=ConsentOut, status_code=201)
async def add_consent(
    contact_id: uuid.UUID,
    body: ConsentCreate,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
) -> ConsentOut:
    contact = await service.get_contact(session, ctx, contact_id, lock=True)
    row = await service.add_consent(
        session, ctx, contact, body=body, settings=settings, request=request
    )
    await session.commit()
    await session.refresh(row)
    return service.consent_out(row, datetime.now(UTC))


@router.post("/contacts/{contact_id}/consents/{consent_id}/revoke", response_model=ConsentOut)
async def revoke_consent(
    contact_id: uuid.UUID,
    consent_id: uuid.UUID,
    body: ConsentRevoke,
    ctx: Manager,
    session: SessionDep,
    request: Request,
) -> ConsentOut:
    contact = await service.get_contact(session, ctx, contact_id)
    row = await service.revoke_consent(
        session, ctx, contact, consent_id=consent_id, reason=body.reason, request=request
    )
    await session.commit()
    await session.refresh(row)
    return service.consent_out(row, datetime.now(UTC))


@router.post("/contacts/{contact_id}/opt-out", response_model=OptOutResult)
async def opt_out(
    contact_id: uuid.UUID, body: OptOutRequest, ctx: Manager, session: SessionDep, request: Request
) -> OptOutResult:
    contact = await service.get_contact(session, ctx, contact_id, lock=True)
    if contact.phone_e164 is None:
        return OptOutResult(suppressed=True, consents_revoked=0, calls_cancelled=0)
    result = await service.record_opt_out(
        session,
        ctx.organization_id,
        contact.phone_e164,
        source="manual",
        actor_user_id=ctx.user.id,
        note=body.note,
        request=request,
    )
    await session.commit()
    return result


@router.get("/suppressions", response_model=Page[SuppressionOut])
async def list_suppressions(
    ctx: Viewer,
    session: SessionDep,
    paging: Annotated[PageParams, Depends(page_params)],
    q: Annotated[str | None, Query(max_length=32)] = None,
) -> Page[SuppressionOut]:
    stmt = select(Suppression).where(Suppression.organization_id == ctx.organization_id)
    digits = _DIGITS.sub("", q or "")
    if digits:
        stmt = stmt.where(Suppression.phone_e164.like(f"%{digits}%"))
    stmt = apply_keyset(stmt, paging, Suppression.created_at, Suppression.id, descending=True)
    rows = list((await session.execute(stmt)).scalars())
    page, cursor = split_page(rows, paging, lambda s: (s.created_at, s.id))
    return Page(items=[SuppressionOut.model_validate(s) for s in page], next_cursor=cursor)


@router.post("/suppressions", response_model=OptOutResult, status_code=201)
async def add_suppression(
    body: SuppressionCreate, ctx: Manager, session: SessionDep, request: Request
) -> OptOutResult:
    result = await service.add_suppression(
        session, ctx, body.phone, reason=body.reason, note=body.note, request=request
    )
    await session.commit()
    return result


@router.post("/suppressions/{suppression_id}/remove", status_code=204)
async def remove_suppression(
    suppression_id: uuid.UUID,
    body: SuppressionRemove,
    ctx: Admin,
    session: SessionDep,
    request: Request,
) -> Response:
    await service.remove_suppression(session, ctx, suppression_id, body.reason, request)
    await session.commit()
    return Response(status_code=204)
