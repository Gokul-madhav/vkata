"""Contacts, tags, consent, suppression, opt-out, erasure and the contact timeline."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Request
from sqlalchemy import ColumnElement, String, delete, false, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import OrgContext
from app.common.phones import mask
from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.modules.analysis.service import erase_for_calls as erase_analysis
from app.modules.appointments.models import Appointment
from app.modules.audit import actions
from app.modules.audit.models import AuditLog
from app.modules.audit.service import record
from app.modules.calls.explain import called_at
from app.modules.calls.models import PHONE_KEYS, Call, CallEvent, CallWebhookEvent, Recording
from app.modules.calls.service import cancel_queued
from app.modules.contacts.models import ConsentRecord, Contact, ContactTag, Suppression
from app.modules.contacts.schemas import (
    ConsentCreate,
    ConsentOut,
    ContactCreate,
    ContactOut,
    ContactSummary,
    ContactUpdate,
    OptOutResult,
    Purpose,
    TimelineItem,
)
from app.modules.conversations.models import FollowUpTask, TranscriptSegment
from app.modules.instant.models import InstantLead
from app.modules.integrations.events import emit

PURPOSES: tuple[Purpose, ...] = ("promotional", "service", "transactional")


def consent_expiry(settings: ApiSettings, purpose: str, captured_at: datetime) -> datetime:
    """Validity per purpose (compliance.md E3), fixed at capture."""
    if purpose == "promotional":
        return captured_at + timedelta(days=settings.consent_validity_promotional_days)
    if purpose == "service":
        return captured_at + timedelta(days=settings.consent_validity_service_days)
    return captured_at + timedelta(minutes=settings.consent_validity_transactional_minutes)


def consent_valid(c: ConsentRecord, now: datetime) -> bool:
    return c.revoked_at is None and c.captured_at <= now < c.expires_at


# ---------- reads ----------


async def get_contact(
    session: AsyncSession, ctx: OrgContext, contact_id: uuid.UUID, *, lock: bool = False
) -> Contact:
    stmt = select(Contact).where(
        Contact.id == contact_id,
        Contact.organization_id == ctx.organization_id,
        Contact.deleted_at.is_(None),
    )
    row = (await session.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if row is None:
        raise AppError("contact_not_found", "Contact not found", 404)
    return row


async def tags_for(session: AsyncSession, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    out: dict[uuid.UUID, list[str]] = defaultdict(list)
    if ids:
        rows = await session.execute(
            select(ContactTag.contact_id, ContactTag.tag)
            .where(ContactTag.contact_id.in_(ids))
            .order_by(ContactTag.tag)
        )
        for cid, tag in rows:
            out[cid].append(tag)
    return out


async def consents_for(
    session: AsyncSession, ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[ConsentRecord]]:
    out: dict[uuid.UUID, list[ConsentRecord]] = defaultdict(list)
    if ids:
        rows = await session.execute(
            select(ConsentRecord)
            .where(ConsentRecord.contact_id.in_(ids))
            .order_by(ConsentRecord.captured_at.desc())
        )
        for c in rows.scalars():
            out[c.contact_id].append(c)
    return out


async def suppressed_phones(
    session: AsyncSession, organization_id: uuid.UUID, phones: Iterable[str | None]
) -> set[str]:
    wanted = {p for p in phones if p}
    if not wanted:
        return set()
    rows = await session.execute(
        select(Suppression.phone_e164).where(
            Suppression.organization_id == organization_id, Suppression.phone_e164.in_(wanted)
        )
    )
    return set(rows.scalars())


async def erased_phones(session: AsyncSession, organization_id: uuid.UUID) -> set[str]:
    rows = await session.scalars(
        select(Suppression.phone_e164).where(
            Suppression.organization_id == organization_id, Suppression.erased_at.is_not(None)
        )
    )
    return set(rows)


async def summaries(
    session: AsyncSession, organization_id: uuid.UUID, contacts: Sequence[Contact]
) -> list[ContactSummary]:
    ids = [c.id for c in contacts]
    tags = await tags_for(session, ids)
    consents = await consents_for(session, ids)
    blocked = await suppressed_phones(session, organization_id, (c.phone_e164 for c in contacts))
    now = datetime.now(UTC)
    return [
        ContactSummary(
            id=c.id,
            phone_e164=c.phone_e164,
            name=c.name,
            status=c.status,  # type: ignore[arg-type]
            tags=tags.get(c.id, []),
            language=c.language,
            suppressed=c.phone_e164 in blocked,
            consent_purposes=[
                p
                for p in PURPOSES
                if any(r.purpose == p and consent_valid(r, now) for r in consents.get(c.id, []))
            ],
            created_at=c.created_at,
        )
        for c in contacts
    ]


async def contact_out(session: AsyncSession, contact: Contact) -> ContactOut:
    (summary,) = await summaries(session, contact.organization_id, [contact])
    now = datetime.now(UTC)
    consents = (await consents_for(session, [contact.id])).get(contact.id, [])
    return ContactOut(
        **summary.model_dump(),
        email=contact.email,
        timezone=contact.timezone,
        custom_fields=contact.custom_fields,
        source=contact.source,
        updated_at=contact.updated_at,
        consents=[consent_out(c, now) for c in consents],
    )


def consent_out(c: ConsentRecord, now: datetime) -> ConsentOut:
    out = ConsentOut.model_validate(c)
    out.valid = consent_valid(c, now)
    return out


# ---------- writes ----------


async def set_tags(
    session: AsyncSession, organization_id: uuid.UUID, contact_id: uuid.UUID, tags: list[str]
) -> None:
    await session.execute(delete(ContactTag).where(ContactTag.contact_id == contact_id))
    if tags:
        await session.execute(
            insert(ContactTag)
            .values(
                [
                    {"organization_id": organization_id, "contact_id": contact_id, "tag": t}
                    for t in tags
                ]
            )
            .on_conflict_do_nothing()
        )


async def existing_by_phone(
    session: AsyncSession, organization_id: uuid.UUID, phone: str
) -> Contact | None:
    return (
        await session.execute(
            select(Contact).where(
                Contact.organization_id == organization_id,
                Contact.phone_e164 == phone,
                Contact.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()


def _duplicate(existing_id: uuid.UUID | None) -> AppError:
    return AppError(
        "contact_exists",
        "A contact with this phone number already exists",
        409,
        {"contact_id": str(existing_id) if existing_id else None, "field": "phone"},
    )


async def create_contact(
    session: AsyncSession, ctx: OrgContext, body: ContactCreate, request: Request | None
) -> Contact:
    existing = await existing_by_phone(session, ctx.organization_id, body.phone)
    if existing is not None:
        raise _duplicate(existing.id)
    contact = Contact(
        organization_id=ctx.organization_id,
        phone_e164=body.phone,
        name=body.name.strip(),
        email=body.email,
        language=body.language,
        timezone=body.timezone,
        custom_fields=body.custom_fields,
        source="manual",
        created_by=ctx.user.id,
    )
    session.add(contact)
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as e:  # a concurrent create of the same number
        raise _duplicate(None) from e
    await set_tags(session, ctx.organization_id, contact.id, body.tags)
    record(
        session,
        action=actions.CONTACT_CREATED,
        entity_type="contact",
        entity_id=contact.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"phone": mask(body.phone), "tags": body.tags},
        request=request,
    )
    return contact


async def update_contact(
    session: AsyncSession,
    ctx: OrgContext,
    contact: Contact,
    body: ContactUpdate,
    request: Request,
) -> Contact:
    if contact.status == "erased":
        raise AppError("contact_erased", "This contact was erased", 409)
    changes = body.model_dump(exclude_unset=True)
    tags = changes.pop("tags", None)
    before: dict[str, Any] = {}
    for key, raw in changes.items():
        value = (raw or "").strip() if key == "name" else raw
        if key in ("language", "timezone", "custom_fields") and value is None:
            continue
        before[key] = getattr(contact, key)
        setattr(contact, key, value)
    if tags is not None:
        before["tags"] = (await tags_for(session, [contact.id])).get(contact.id, [])
        await set_tags(session, ctx.organization_id, contact.id, tags)
        changes["tags"] = tags
    if changes.get("status") == "do_not_call":
        await cancel_queued(
            session, ctx.organization_id, contact_id=contact.id, reason="contact set do-not-call"
        )
    contact.updated_at = datetime.now(UTC)
    record(
        session,
        action=actions.CONTACT_UPDATED,
        entity_type="contact",
        entity_id=contact.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        before={k: v for k, v in before.items() if k not in ("name", "email", "custom_fields")},
        after={k: v for k, v in changes.items() if k not in ("name", "email", "custom_fields")}
        | {"fields_changed": sorted(changes)},
        request=request,
    )
    return contact


async def delete_contact(
    session: AsyncSession, ctx: OrgContext, contact: Contact, request: Request
) -> None:
    """Soft delete: hidden everywhere, history kept. Consent and suppression stay."""
    contact.deleted_at = datetime.now(UTC)
    await session.flush()
    await cancel_queued(
        session, ctx.organization_id, contact_id=contact.id, reason="contact deleted"
    )
    record(
        session,
        action=actions.CONTACT_DELETED,
        entity_type="contact",
        entity_id=contact.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        request=request,
    )


# Phone numbers in raw provider callbacks (Plivo: From, To).
_PHONE_KEYS = literal(list(PHONE_KEYS), ARRAY(String))


async def erase_by_phone(
    session: AsyncSession, ctx: OrgContext, phone_e164: str, request: Request
) -> tuple[bool, list[uuid.UUID]]:
    """Erase whoever has this number, also when their contact was deleted earlier.
    (did we hold anything about them, recordings to delete)"""
    org_id = ctx.organization_id
    held = False
    for column in (Contact, InstantLead, Appointment):
        held |= bool(
            await session.scalar(
                select(column.id)
                .where(column.organization_id == org_id, column.phone_e164 == phone_e164)
                .limit(1)
            )
        )
    held |= bool(
        await session.scalar(
            select(Call.id)
            .where(Call.organization_id == org_id, Call.to_e164 == phone_e164)
            .limit(1)
        )
    )
    return held, await _erase(session, ctx, None, phone_e164, request)


async def erase_contact(
    session: AsyncSession, ctx: OrgContext, contact: Contact, request: Request
) -> list[uuid.UUID]:
    return await _erase(session, ctx, contact.id, contact.phone_e164, request)


async def _erase(
    session: AsyncSession,
    ctx: OrgContext,
    contact_id: uuid.UUID | None,
    phone: str | None,
    request: Request,
) -> list[uuid.UUID]:
    """DPDP erasure: personal data is removed for good. The number stays on the suppression
    list (reason `erasure`) so the person is never called again, e.g. by a later import.
    Everything in this organization with the same number goes, also what hangs on an earlier,
    deleted contact, on a lead or on a test call without a contact.
    Recordings become unavailable at once; returns their ids so the caller can enqueue the
    deletion of the stored files. Raw provider callbacks lose their phone numbers."""
    now = datetime.now(UTC)
    org_id = ctx.organization_id
    # Never compare with None here: "contact_id IS NULL" would match other people's rows.
    same = Contact.id == contact_id if contact_id else false()
    their_calls = Call.contact_id == contact_id if contact_id else false()
    if phone:
        same |= Contact.phone_e164 == phone
        their_calls |= Call.to_e164 == phone
    people = list(
        (
            await session.scalars(
                select(Contact).where(Contact.organization_id == org_id, same).with_for_update()
            )
        ).all()
    )
    ids = [p.id for p in people]
    for i in ids:
        await cancel_queued(session, org_id, contact_id=i, reason="contact erased")
    if phone:
        await cancel_queued(session, org_id, phone_e164=phone, reason="contact erased")
        await _suppress(
            session,
            ctx.organization_id,
            phone,
            reason="erasure",
            source="api",
            call_id=None,
            actor=ctx.user.id,
            note="",
        )
        # Somebody who opted out earlier is already on the list: now it is for good.
        await session.execute(
            update(Suppression)
            .where(Suppression.organization_id == org_id, Suppression.phone_e164 == phone)
            .values(reason="erasure", note="", erased_at=now)
        )
    await session.execute(
        update(ConsentRecord)
        .where(ConsentRecord.contact_id.in_(ids), ConsentRecord.revoked_at.is_(None))
        .values(revoked_at=now, revoked_reason="contact erased")
    )
    call_ids = list(
        (
            await session.scalars(
                update(Call)
                .where(Call.organization_id == org_id, their_calls | Call.contact_id.in_(ids))
                .values(to_e164=None)
                .returning(Call.id)
            )
        ).all()
    )
    recording_ids = list(
        (
            await session.execute(
                update(Recording)
                .where(Recording.call_id.in_(call_ids), Recording.status != "deleted")
                .values(status="deleted", source_url=None)
                .returning(Recording.id)
            )
        ).scalars()
    )
    await session.execute(
        update(CallWebhookEvent)
        .where(CallWebhookEvent.call_id.in_(call_ids))
        .values(payload=CallWebhookEvent.payload.op("-")(_PHONE_KEYS))
    )
    # Phase 6: what was said on those calls, and the follow-ups written from it.
    await session.execute(
        update(TranscriptSegment)
        .where(TranscriptSegment.call_id.in_(call_ids))
        .values(text="[erased]")
    )
    await session.execute(
        update(FollowUpTask)
        .where(FollowUpTask.contact_id.in_(ids) | FollowUpTask.call_id.in_(call_ids))
        .values(
            details="[erased]", requested_time=None, notes="", status="cancelled", updated_at=now
        )
    )
    # Calendar bookings, also ones typed in by hand with this number.
    theirs = Appointment.contact_id.in_(ids) | Appointment.call_id.in_(call_ids)
    if phone:
        theirs |= Appointment.phone_e164 == phone
    theirs &= Appointment.organization_id == ctx.organization_id
    await session.execute(
        update(Appointment)
        .where(theirs, Appointment.status == "booked", Appointment.starts_at > now)
        .values(status="cancelled")
    )
    booking_ids = (
        await session.scalars(
            update(Appointment)
            .where(theirs)
            .values(name="[erased]", phone_e164=None, details="", notes="", updated_at=now)
            .returning(Appointment.id)
        )
    ).all()
    for bid in booking_ids:  # takes the copy out of Google Calendar
        await emit(
            session, ctx.organization_id, "appointment.updated", {"appointment_id": str(bid)}
        )
    await erase_analysis(session, call_ids)  # Phase 7: summaries and correction notes
    # Instant leads: what the person typed into a lead form.
    their_leads: list[ColumnElement[bool]] = [InstantLead.contact_id.in_(ids)]
    if phone:
        their_leads.append(InstantLead.phone_e164 == phone)
    await session.execute(
        update(InstantLead)
        .where(InstantLead.organization_id == org_id, or_(*their_leads))
        .values(name="", phone_e164=None, fields={}, ip_hash="", reason="[erased]")
    )
    for person in people:
        await set_tags(session, org_id, person.id, [])
        person.phone_e164 = None
        person.name = ""
        person.email = None
        person.custom_fields = {}
        person.status = "erased"
        person.deleted_at = now
    record(
        session,
        action=actions.CONTACT_ERASED,
        entity_type="contact",
        entity_id=contact_id or next(iter(ids), None),
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        request=request,
    )
    return recording_ids


async def add_consent(
    session: AsyncSession,
    ctx: OrgContext,
    contact: Contact,
    *,
    body: ConsentCreate,
    settings: ApiSettings,
    request: Request,
) -> ConsentRecord:
    if contact.status != "active":
        raise AppError("contact_not_active", "Consent can only be added to active contacts", 409)
    now = datetime.now(UTC)
    captured = body.captured_at or now
    if captured.tzinfo is None:
        raise AppError("invalid_captured_at", "captured_at needs a time zone", 422)
    if captured > now + timedelta(minutes=5):
        raise AppError("invalid_captured_at", "Consent cannot be captured in the future", 422)
    row = ConsentRecord(
        organization_id=ctx.organization_id,
        contact_id=contact.id,
        purpose=body.purpose,
        source=body.source,
        captured_at=captured,
        expires_at=consent_expiry(settings, body.purpose, captured),
        evidence_ref=body.evidence_ref.strip(),
        dlt_registered=body.dlt_registered,
        dlt_consent_ref=body.dlt_consent_ref,
        created_by=ctx.user.id,
    )
    session.add(row)
    await session.flush()
    record(
        session,
        action=actions.CONSENT_RECORDED,
        entity_type="contact",
        entity_id=contact.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={
            "consent_id": str(row.id),
            "purpose": row.purpose,
            "source": row.source,
            "expires_at": row.expires_at.isoformat(),
            "dlt_registered": row.dlt_registered,
        },
        request=request,
    )
    return row


async def revoke_consent(
    session: AsyncSession,
    ctx: OrgContext,
    contact: Contact,
    *,
    consent_id: uuid.UUID,
    reason: str,
    request: Request,
) -> ConsentRecord:
    row = (
        await session.execute(
            select(ConsentRecord)
            .where(ConsentRecord.id == consent_id, ConsentRecord.contact_id == contact.id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        raise AppError("consent_not_found", "Consent record not found", 404)
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        row.revoked_reason = reason.strip() or "revoked"
        record(
            session,
            action=actions.CONSENT_REVOKED,
            entity_type="contact",
            entity_id=contact.id,
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user.id,
            after={"consent_id": str(row.id), "purpose": row.purpose},
            request=request,
        )
    return row


# ---------- suppression and opt-out ----------


async def _suppress(
    session: AsyncSession,
    organization_id: uuid.UUID,
    phone: str,
    *,
    reason: str,
    source: str,
    call_id: uuid.UUID | None,
    actor: uuid.UUID | None,
    note: str,
) -> bool:
    """Insert; True if new. An existing entry keeps its original reason."""
    result = await session.execute(
        insert(Suppression)
        .values(
            id=uuid.uuid4(),
            organization_id=organization_id,
            phone_e164=phone,
            reason=reason,
            source=source,
            source_call_id=call_id,
            note=note,
            created_by=actor,
        )
        .on_conflict_do_nothing(index_elements=["organization_id", "phone_e164"])
        .returning(Suppression.id)
    )
    return result.scalar_one_or_none() is not None


async def add_suppression(
    session: AsyncSession,
    ctx: OrgContext,
    phone: str,
    *,
    reason: str,
    note: str,
    request: Request,
) -> OptOutResult:
    """A manual entry has the same effect as an opt-out: consents revoked, queued calls gone."""
    return await record_opt_out(
        session,
        ctx.organization_id,
        phone,
        reason=reason,
        source="manual",
        actor_user_id=ctx.user.id,
        note=note,
        request=request,
        action=actions.SUPPRESSION_ADDED,
    )


async def record_opt_out(
    session: AsyncSession,
    organization_id: uuid.UUID,
    phone: str,
    *,
    reason: str = "opt_out",
    source: str = "api",
    call_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    note: str = "",
    request: Request | None = None,
    action: str = actions.CONTACT_OPTED_OUT,
) -> OptOutResult:
    """Stop calling this number, in one transaction (compliance.md F1-F4): suppress it, revoke
    every live consent of its contacts, mark them do-not-call, cancel queued calls. Safe to
    repeat. Used by the UI, the API and (Phase 5+) the in-call opt-out tool."""
    now = datetime.now(UTC)
    added = await _suppress(
        session,
        organization_id,
        phone,
        reason=reason,
        source=source,
        call_id=call_id,
        actor=actor_user_id,
        note=note,
    )
    contact_ids = list(
        (
            await session.execute(
                select(Contact.id).where(
                    Contact.organization_id == organization_id,
                    Contact.phone_e164 == phone,
                    Contact.deleted_at.is_(None),
                )
            )
        ).scalars()
    )
    revoked = 0
    if contact_ids:
        result = await session.execute(
            update(ConsentRecord)
            .where(ConsentRecord.contact_id.in_(contact_ids), ConsentRecord.revoked_at.is_(None))
            .values(revoked_at=now, revoked_reason=f"suppressed: {reason}")
        )
        revoked = result.rowcount or 0  # type: ignore[attr-defined]
        await session.execute(
            update(Contact)
            .where(Contact.id.in_(contact_ids), Contact.status == "active")
            .values(status="do_not_call", updated_at=now)
        )
    cancelled = await cancel_queued(
        session, organization_id, phone_e164=phone, reason=f"suppressed: {reason}"
    )
    record(
        session,
        action=action,
        entity_type="contact" if len(contact_ids) == 1 else "suppression",
        entity_id=contact_ids[0] if len(contact_ids) == 1 else None,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        after={
            "phone": mask(phone),
            "reason": reason,
            "source": source,
            "new": added,
            "consents_revoked": revoked,
            "calls_cancelled": cancelled,
        },
        request=request,
    )
    return OptOutResult(suppressed=True, consents_revoked=revoked, calls_cancelled=cancelled)


async def remove_suppression(
    session: AsyncSession, ctx: OrgContext, suppression_id: uuid.UUID, why: str, request: Request
) -> None:
    row = (
        await session.execute(
            select(Suppression)
            .where(
                Suppression.id == suppression_id,
                Suppression.organization_id == ctx.organization_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        raise AppError("suppression_not_found", "Suppression entry not found", 404)
    if row.reason in ("erasure", "complaint"):
        raise AppError(
            "suppression_locked",
            "This number stays on the list: the person asked to be deleted, or complained.",
            409,
        )
    await session.delete(row)
    record(
        session,
        action=actions.SUPPRESSION_REMOVED,
        entity_type="suppression",
        entity_id=row.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        before={"phone": mask(row.phone_e164), "reason": row.reason},
        after={"why": why},
        request=request,
    )


# ---------- timeline ----------

_AUDIT_TITLES = {
    actions.CONTACT_CREATED: "Contact created",
    actions.CONTACT_UPDATED: "Contact updated",
    actions.CONSENT_RECORDED: "Consent recorded",
    actions.CONSENT_REVOKED: "Consent revoked",
    actions.CONTACT_OPTED_OUT: "Opted out",
    actions.SUPPRESSION_ADDED: "Added to the suppression list",
    actions.IMPORT_COMPLETED: "Imported",
}


async def timeline(session: AsyncSession, contact: Contact, limit: int = 100) -> list[TimelineItem]:
    """Newest first: audit entries about the contact, calls, and each call's status changes."""
    items: list[TimelineItem] = []
    audits = await session.execute(
        select(AuditLog)
        .where(AuditLog.entity_type == "contact", AuditLog.entity_id == contact.id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    )
    for a in audits.scalars():
        items.append(
            TimelineItem(
                at=a.created_at,
                kind="audit",
                title=_AUDIT_TITLES.get(a.action, a.action),
                detail=a.after or {},
            )
        )
    calls = list(
        (
            await session.execute(
                select(Call)
                .where(Call.contact_id == contact.id)
                .order_by(Call.created_at.desc())
                .limit(limit)
            )
        ).scalars()
    )
    for c in calls:
        items.append(
            TimelineItem(
                at=called_at(c),
                kind="call",
                title=f"Call attempt {c.attempt_no}: {c.status.replace('_', ' ')}",
                detail={
                    "call_id": str(c.id),
                    "campaign_id": str(c.campaign_id) if c.campaign_id else None,
                    "status": c.status,
                    "blocked_reasons": c.blocked_reasons,
                    "duration_s": c.duration_s,
                },
            )
        )
    if calls:
        events = await session.execute(
            select(CallEvent)
            .where(CallEvent.call_id.in_([c.id for c in calls]), CallEvent.ignored.is_(False))
            .order_by(CallEvent.occurred_at.desc())
            .limit(limit)
        )
        for e in events.scalars():
            items.append(
                TimelineItem(
                    at=e.occurred_at,
                    kind="call_event",
                    title=f"Call {e.to_status.replace('_', ' ')}",
                    detail={"call_id": str(e.call_id), "source": e.source, "reason": e.reason},
                )
            )
    items.sort(key=lambda i: i.at, reverse=True)
    return items[:limit]


async def tag_counts(session: AsyncSession, organization_id: uuid.UUID) -> list[tuple[str, int]]:
    rows = await session.execute(
        select(ContactTag.tag, func.count())
        .join(Contact, Contact.id == ContactTag.contact_id)
        .where(ContactTag.organization_id == organization_id, Contact.deleted_at.is_(None))
        .group_by(ContactTag.tag)
        .order_by(ContactTag.tag)
    )
    return [(t, int(n)) for t, n in rows]
