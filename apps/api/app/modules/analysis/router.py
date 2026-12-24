"""Call analysis API (Phase 7). AI values are always returned next to any human correction.

- GET  /calls/{id}/analysis              viewer: AI result, evidence, corrections, shown values
- POST /calls/{id}/analysis/corrections  agent+: correct one field (append-only)
- POST /calls/{id}/analysis/rerun        manager+: analyse again (corrections are kept)
- GET  /analysis/dataset                 manager+: corrected calls as JSONL (audited)
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import Manager, OrgContext, SessionDep, SettingsDep, Viewer, require_role
from app.core.errors import AppError
from app.modules.analysis.models import AnalysisCorrection, CallAnalysis
from app.modules.analysis.service import (
    CORRECTABLE,
    LABEL_FIELDS,
    add_correction,
    ai_value,
    corrections_for,
    requeue,
    transcript_deleted,
)
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.calls.models import Call
from app.modules.conversations.models import TranscriptSegment
from app.modules.members.roles import Role

router = APIRouter(tags=["analysis"])
AgentPlus = Annotated[OrgContext, Depends(require_role(Role.AGENT))]


class EvidenceOut(BaseModel):
    seq: int
    quote: str


class CorrectionOut(BaseModel):
    id: uuid.UUID
    field: str
    ai_value: Any
    corrected_value: Any
    note: str
    corrected_by: uuid.UUID | None
    created_at: datetime


class FieldOut(BaseModel):
    name: str
    value: Any  # shown: latest correction, else AI
    ai_value: Any
    confidence: float | None
    evidence: list[EvidenceOut]
    corrected: bool


class AnalysisOut(BaseModel):
    status: str  # not_analysed | pending | done | failed
    source: str | None = None
    model: str | None = None
    prompt_version: str | None = None
    analysed_at: datetime | None = None
    error: str | None = None
    fields: list[FieldOut] = []
    objections: list[dict[str, Any]] = []
    summary: dict[str, Any] = {}
    dropped_evidence: int = 0
    corrections: list[CorrectionOut] = []


class CorrectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: str
    value: Any
    note: str = Field(default="", max_length=500)


async def _call(session: SessionDep, ctx: OrgContext, call_id: uuid.UUID) -> Call:
    call = await session.get(Call, call_id)
    if call is None or call.organization_id != ctx.organization_id:
        raise AppError("call_not_found", "Call not found", 404)
    return call


async def _analysis(session: SessionDep, call: Call) -> CallAnalysis | None:
    return (
        await session.execute(select(CallAnalysis).where(CallAnalysis.call_id == call.id))
    ).scalar_one_or_none()


def _confidence_and_evidence(row: CallAnalysis, name: str) -> tuple[float | None, list[Any]]:
    key = {"satisfaction_score": "satisfaction"}.get(name, name)
    part = (row.result or {}).get(key)
    if not isinstance(part, dict) or name == "summary":
        return None, []
    conf = part.get("confidence")
    return (float(conf) if conf is not None else None), list(part.get("evidence") or [])


async def _out(session: SessionDep, row: CallAnalysis | None) -> AnalysisOut:
    if row is None:
        return AnalysisOut(status="not_analysed")
    corrections = await corrections_for(session, row)
    corrected = {c.field for c in corrections}
    fields = []
    for name in CORRECTABLE:
        conf, evidence = _confidence_and_evidence(row, name)
        fields.append(
            FieldOut(
                name=name,
                value=getattr(row, name),
                ai_value=ai_value(row, name),
                confidence=conf,
                evidence=[EvidenceOut(**e) for e in evidence],
                corrected=name in corrected,
            )
        )
    result = row.result or {}
    return AnalysisOut(
        status=row.status,
        source=row.source,
        model=row.model,
        prompt_version=row.prompt_version,
        analysed_at=row.analysed_at,
        error=row.error,
        fields=fields,
        objections=list(result.get("objections") or []),
        summary=dict(result.get("summary") or {}),
        dropped_evidence=int(result.get("dropped_evidence") or 0),
        corrections=[
            CorrectionOut(
                id=c.id,
                field=c.field,
                ai_value=c.ai_value,
                corrected_value=c.corrected_value,
                note=c.note,
                corrected_by=c.corrected_by,
                created_at=c.created_at,
            )
            for c in corrections
        ],
    )


@router.get("/calls/{call_id}/analysis", response_model=AnalysisOut)
async def get_analysis(call_id: uuid.UUID, ctx: Viewer, session: SessionDep) -> AnalysisOut:
    call = await _call(session, ctx, call_id)
    return await _out(session, await _analysis(session, call))


@router.post("/calls/{call_id}/analysis/corrections", response_model=AnalysisOut, status_code=201)
async def correct_analysis(
    call_id: uuid.UUID, body: CorrectionIn, ctx: AgentPlus, session: SessionDep, request: Request
) -> AnalysisOut:
    call = await _call(session, ctx, call_id)
    row = await _analysis(session, call)
    if row is None or row.status != "done":
        raise AppError("analysis_not_ready", "This call has no finished analysis yet.", 409)
    try:
        c = await add_correction(
            session,
            row,
            field=body.field,
            value=body.value,
            note=body.note,
            user_id=ctx.user.id,
        )
    except ValueError as e:
        raise AppError("invalid_correction", str(e), 422, {"field": body.field}) from e
    record(
        session,
        action=actions.ANALYSIS_CORRECTED,
        entity_type="call",
        entity_id=call.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        # The summary is free text about the caller: only say it changed.
        before={"field": c.field, "value": c.ai_value if c.field != "summary" else "…"},
        after={"value": c.corrected_value if c.field != "summary" else "…"},
        request=request,
    )
    await session.commit()
    await session.refresh(row)
    return await _out(session, row)


@router.post("/calls/{call_id}/analysis/rerun", response_model=AnalysisOut, status_code=202)
async def rerun_analysis(
    call_id: uuid.UUID,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
) -> AnalysisOut:
    call = await _call(session, ctx, call_id)
    if call.ended_at is None:
        raise AppError("call_not_ended", "The call hasn't ended yet.", 409)
    if await transcript_deleted(session, call.id):
        # The analysis we have is the only thing left of the talk: don't overwrite it.
        raise AppError(
            "transcript_deleted",
            "The text of this call was deleted, so it can't be analysed again.",
            409,
        )
    row = await _analysis(session, call)
    if row is not None:
        row.status = "pending"
        row.error = None
    await requeue(session, call, settings)
    record(
        session,
        action=actions.ANALYSIS_RERUN,
        entity_type="call",
        entity_id=call.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        request=request,
    )
    await session.commit()
    return await _out(session, row) if row else AnalysisOut(status="pending")


@router.get("/analysis/dataset")
async def export_dataset(ctx: Manager, session: SessionDep, request: Request) -> StreamingResponse:
    """Calls with at least one correction, as JSON lines: transcript, the AI values and the
    human labels. The evaluation script (scripts/eval_analysis.py) scores a model on it."""
    rows = (
        (
            await session.execute(
                select(CallAnalysis)
                .where(
                    CallAnalysis.organization_id == ctx.organization_id,
                    CallAnalysis.source == "llm",
                    CallAnalysis.id.in_(select(AnalysisCorrection.call_analytics_id)),
                )
                .order_by(CallAnalysis.analysed_at)
            )
        )
        .scalars()
        .all()
    )
    lines: list[str] = []
    for row in rows:
        segs = (
            await session.execute(
                select(TranscriptSegment)
                .where(TranscriptSegment.call_id == row.call_id)
                .order_by(TranscriptSegment.seq)
            )
        ).scalars()
        latest: dict[str, Any] = {}
        for c in await corrections_for(session, row):
            latest[c.field] = c.corrected_value
        call = await session.get(Call, row.call_id)
        lines.append(
            json.dumps(
                {
                    "call_id": str(row.call_id),
                    "agent_version_id": str(call.agent_version_id) if call else None,
                    "model": row.model,
                    "prompt_version": row.prompt_version,
                    "transcript": [
                        {"seq": s.seq, "speaker": s.speaker, "text": s.text} for s in segs
                    ],
                    "ai": {f: ai_value(row, f) for f in (*LABEL_FIELDS, "satisfaction_score")},
                    "labels": latest,
                },
                ensure_ascii=False,
            )
        )
    record(
        session,
        action=actions.ANALYSIS_DATASET_EXPORTED,
        entity_type="organization",
        entity_id=ctx.organization_id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"calls": len(lines)},
        request=request,
    )
    await session.commit()

    async def body() -> AsyncIterator[bytes]:
        for line in lines:
            yield (line + "\n").encode()

    return StreamingResponse(
        body(),
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="analysis-dataset.jsonl"'},
    )
