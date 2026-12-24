"""/contact-imports: upload -> map columns -> preview -> confirm -> background import."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.api.deps import Manager, SessionDep, SettingsDep, StorageDep, TasksDep, Viewer
from app.common.pagination import Page, PageParams, apply_keyset, page_params, split_page
from app.common.storage import StorageError
from app.common.tasks import try_enqueue
from app.core.errors import AppError
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.contacts import imports
from app.modules.contacts.imports import ColumnMapping, ImportError_, ImportOptions
from app.modules.contacts.models import ContactImport

router = APIRouter(prefix="/contact-imports", tags=["contacts"])
TASK = "contacts.import_file"


class ImportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    file_format: str
    size_bytes: int
    status: str
    columns: list[str]
    rows_total: int
    rows_created: int
    rows_updated: int
    rows_skipped: int
    rows_failed: int
    has_error_report: bool = False
    error: str | None
    created_at: datetime
    completed_at: datetime | None


class UploadOut(ImportOut):
    suggested_mapping: ColumnMapping | None
    sample: list[list[str]]  # first rows as uploaded, for the mapping step


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mapping: ColumnMapping
    on_duplicate: Literal["skip", "update"] = "skip"


class PreviewOut(BaseModel):
    counts: dict[str, int]
    rows: list[dict[str, Any]]


def _out(imp: ContactImport) -> ImportOut:
    out = ImportOut.model_validate(imp)
    out.has_error_report = imp.error_report_s3_key is not None
    return out


async def _get(
    session: SessionDep, org_id: uuid.UUID, import_id: uuid.UUID, *, lock: bool = False
) -> ContactImport:
    stmt = select(ContactImport).where(
        ContactImport.id == import_id, ContactImport.organization_id == org_id
    )
    imp = (await session.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if imp is None:
        raise AppError("import_not_found", "Import not found", 404)
    return imp


def _gone() -> AppError:
    return AppError(
        "import_file_gone",
        "We don't keep this file any more: files are deleted after the import, or after "
        "24 hours. Upload it again.",
        410,
    )


async def _load(
    storage: StorageDep, settings: SettingsDep, imp: ContactImport
) -> tuple[list[str], list[list[str]]]:
    if imp.status != "uploaded" or imp.file_deleted_at is not None:
        raise _gone()
    try:
        data = await asyncio.to_thread(storage.get_bytes, imp.s3_key)
    except StorageError as e:
        raise _gone() from e
    try:
        # In a thread: reading a large file would hold up every other request.
        return await asyncio.to_thread(
            imports.read_table, data, imp.file_format, settings.contact_import_max_rows
        )
    except ImportError_ as e:
        raise AppError("import_unreadable", str(e), 422) from e


@router.post("", response_model=UploadOut, status_code=201)
async def upload(
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    storage: StorageDep,
    request: Request,
    file: Annotated[UploadFile, File()],
) -> UploadOut:
    filename = (file.filename or "contacts").rsplit("/", 1)[-1].rsplit("\\", 1)[-1][:200]
    try:
        fmt = imports.detect_format(filename)
    except ImportError_ as e:
        raise AppError("unsupported_file_type", str(e), 415) from e
    limit = settings.contact_import_max_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise AppError(
            "file_too_large", f"The file is larger than {settings.contact_import_max_mb} MB", 413
        )
    try:
        columns, rows = await asyncio.to_thread(
            imports.read_table, data, fmt, settings.contact_import_max_rows
        )
    except ImportError_ as e:
        raise AppError("import_unreadable", str(e), 422) from e
    import_id = uuid.uuid4()
    key = f"orgs/{ctx.organization_id}/contact-imports/{import_id}/source.{fmt}"
    await asyncio.to_thread(storage.put_bytes, key, data, "application/octet-stream")
    imp = ContactImport(
        id=import_id,
        organization_id=ctx.organization_id,
        filename=filename,
        s3_key=key,
        file_format=fmt,
        size_bytes=len(data),
        columns=columns,
        rows_total=len(rows),
        created_by=ctx.user.id,
    )
    session.add(imp)
    record(
        session,
        action=actions.IMPORT_UPLOADED,
        entity_type="contact_import",
        entity_id=import_id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"filename": filename, "rows": len(rows), "size_bytes": len(data)},
        request=request,
    )
    await session.commit()
    await session.refresh(imp)
    return UploadOut(
        **_out(imp).model_dump(),
        suggested_mapping=imports.suggest_mapping(columns),
        sample=rows[:5],
    )


@router.get("", response_model=Page[ImportOut])
async def list_imports(
    ctx: Viewer, session: SessionDep, paging: Annotated[PageParams, Depends(page_params)]
) -> Page[ImportOut]:
    stmt = select(ContactImport).where(ContactImport.organization_id == ctx.organization_id)
    stmt = apply_keyset(stmt, paging, ContactImport.created_at, ContactImport.id, descending=True)
    rows = list((await session.execute(stmt)).scalars())
    page, cursor = split_page(rows, paging, lambda i: (i.created_at, i.id))
    return Page(items=[_out(i) for i in page], next_cursor=cursor)


@router.get("/{import_id}", response_model=ImportOut)
async def get_import(import_id: uuid.UUID, ctx: Viewer, session: SessionDep) -> ImportOut:
    return _out(await _get(session, ctx.organization_id, import_id))


@router.post("/{import_id}/preview", response_model=PreviewOut)
async def preview(
    import_id: uuid.UUID,
    body: PreviewRequest,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    storage: StorageDep,
) -> PreviewOut:
    """Validate every row with this mapping, without writing anything."""
    imp = await _get(session, ctx.organization_id, import_id)
    columns, raw = await _load(storage, settings, imp)
    try:
        rows = imports.validate_rows(columns, raw, body.mapping)
    except ImportError_ as e:
        raise AppError("invalid_mapping", str(e), 422) from e
    await imports.classify(session, ctx.organization_id, rows, body.on_duplicate)
    return PreviewOut(counts=imports.summarise(rows), rows=imports.preview_rows(rows))


@router.post("/{import_id}/confirm", response_model=ImportOut, status_code=202)
async def confirm(
    import_id: uuid.UUID,
    body: ImportOptions,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    storage: StorageDep,
    tasks: TasksDep,
    request: Request,
) -> ImportOut:
    imp = await _get(session, ctx.organization_id, import_id, lock=True)
    if imp.status != "uploaded":
        if imp.status in ("importing", "completed") and imp.options == body.model_dump(mode="json"):
            return _out(imp)  # a retried confirm: same answer, no second task
        raise AppError("import_not_pending", "This import was already confirmed", 409)
    columns, raw = await _load(storage, settings, imp)
    try:
        imports.validate_rows(columns, raw[:1], body.mapping)  # mapping refers to real columns
    except ImportError_ as e:
        raise AppError("invalid_mapping", str(e), 422) from e
    imp.status = "importing"
    imp.column_mapping = body.mapping.model_dump(mode="json")
    imp.options = body.model_dump(mode="json")
    record(
        session,
        action=actions.IMPORT_CONFIRMED,
        entity_type="contact_import",
        entity_id=imp.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={
            "on_duplicate": body.on_duplicate,
            "tags": body.tags,
            "consent_purpose": body.consent.purpose if body.consent else None,
        },
        request=request,
    )
    await session.commit()
    # An unreachable queue only delays it: telephony.repair queues it again.
    try_enqueue(tasks, TASK, str(ctx.organization_id), str(imp.id))
    await session.refresh(imp)
    return _out(imp)


@router.get("/{import_id}/errors.csv")
async def error_report(
    import_id: uuid.UUID, ctx: Manager, session: SessionDep, storage: StorageDep
) -> Response:
    imp = await _get(session, ctx.organization_id, import_id)
    if imp.error_report_s3_key is None:
        raise AppError(
            "no_error_report",
            "This import has no error report. Reports are kept for 24 hours.",
            404,
        )
    try:
        data = await asyncio.to_thread(storage.get_bytes, imp.error_report_s3_key)
    except StorageError as e:
        raise _gone() from e
    stem = imp.filename.rsplit(".", 1)[0][:80] or "contacts"
    return Response(
        content=data,
        media_type="text/csv; charset=utf-8",
        # Headers are Latin-1: a name in Telugu or Hindi goes in the UTF-8 form (RFC 6266).
        headers={
            "Content-Disposition": 'attachment; filename="contacts-errors.csv"; '
            f"filename*=UTF-8''{quote(stem, safe='')}-errors.csv"
        },
    )
