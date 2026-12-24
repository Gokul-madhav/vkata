"""Contact import: parse CSV/XLSX, map columns, validate rows, preview, then import in batches
(Celery task `contacts.import_file`) and write a downloadable error report.

Rows are validated with the same rules as the API (E.164 India, tags, fields). Duplicate
numbers inside a file keep the first row. Numbers on the suppression list are never imported,
so an opt-out or an erasure cannot come back through a spreadsheet.
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import re
import uuid
import zipfile
from collections.abc import Container, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.common.phones import InvalidPhone, normalize_in
from app.common.storage import ObjectStorage, StorageError
from app.core.settings import ApiSettings
from app.database.tenant import set_tenant
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.contacts.models import ConsentRecord, Contact, ContactImport
from app.modules.contacts.schemas import (
    FIELD_KEY_RE,
    MAX_TAGS,
    ConsentSource,
    Evidence,
    Purpose,
    check_timezone,
    clean_custom_fields,
    clean_tags,
)
from app.modules.contacts.service import (
    consent_expiry,
    erased_phones,
    set_tags,
    suppressed_phones,
    tags_for,
)

log = logging.getLogger(__name__)

INDIA = ZoneInfo("Asia/Kolkata")  # a date in a file is a day in India
TARGETS = ("phone", "name", "email", "language", "timezone", "tags", "consent_captured_at")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_LANG = re.compile(r"^[a-z]{2}-IN$")
PREVIEW_ROWS = 50
BATCH = 500
MAX_XLSX_UNPACKED = 200 * 1024 * 1024


class ImportError_(Exception):
    """The file can't be read as a table (message is user-facing)."""


# ---------- options ----------


class ImportConsent(BaseModel):
    """Consent the org attests it holds for every row of this file."""

    model_config = ConfigDict(extra="forbid")

    purpose: Purpose
    source: ConsentSource
    evidence_ref: Evidence = Field(max_length=400)
    dlt_registered: bool = False


class ColumnMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: dict[str, str]  # target -> column header
    custom_fields: dict[str, str] = Field(default_factory=dict)  # field key -> column header

    @field_validator("fields")
    @classmethod
    def _targets(cls, v: dict[str, str]) -> dict[str, str]:
        unknown = set(v) - set(TARGETS)
        if unknown:
            raise ValueError(f"Unknown target fields: {', '.join(sorted(unknown))}")
        if "phone" not in v:
            raise ValueError("Map a column to the phone number")
        return v

    @field_validator("custom_fields")
    @classmethod
    def _custom(cls, v: dict[str, str]) -> dict[str, str]:
        for key in v:
            if not FIELD_KEY_RE.match(key):
                raise ValueError(f"Field name {key!r}: lowercase letters, digits and _ (max 40)")
        return v


class ImportOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mapping: ColumnMapping
    on_duplicate: Literal["skip", "update"] = "skip"
    tags: list[str] = Field(default_factory=list)  # added to every imported contact
    consent: ImportConsent | None = None

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        return clean_tags(v)


# ---------- reading files ----------


def detect_format(filename: str) -> Literal["csv", "xlsx"]:
    lower = filename.lower()
    if lower.endswith(".csv"):
        return "csv"
    if lower.endswith(".xlsx"):
        return "xlsx"
    raise ImportError_("Upload a .csv or .xlsx file.")


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))  # Excel stores phone numbers as floats
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value).strip()


class Line(list[str]):
    """The cells of one row, with its row number in the file as Excel shows it."""

    number = 0


def read_table(data: bytes, file_format: str, max_rows: int) -> tuple[list[str], list[list[str]]]:
    """Header and rows as strings. Raises ImportError_ for unreadable or oversized files."""
    rows = _read_xlsx(data) if file_format == "xlsx" else _read_csv(data)
    try:
        header = next(rows)
    except StopIteration as e:
        raise ImportError_("The file is empty.") from e
    columns = [c.strip() for c in header]
    while columns and not columns[-1]:
        columns.pop()
    if not columns or not any(columns):
        raise ImportError_("The first row must hold the column names.")
    if len(set(columns)) != len(columns):
        raise ImportError_("Two columns have the same name. Rename one and upload again.")
    body: list[list[str]] = []
    for number, row in enumerate(rows, start=2):
        if not any(cell.strip() for cell in row):
            continue  # blank lines
        if len(body) >= max_rows:
            raise ImportError_(f"The file has more than {max_rows:,} rows. Split it and retry.")
        line = Line([*row[: len(columns)], *[""] * (len(columns) - len(row))])
        line.number = number
        body.append(line)
    if not body:
        raise ImportError_("The file has a header but no rows.")
    return columns, body


def _decode(data: bytes) -> str:
    # Excel's "Unicode Text" and Notepad's "Unicode" are UTF-16: with a mark at the start, or
    # with a zero byte beside every plain letter.
    encoding = ""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    elif len(data) > 1 and b"\x00" in data[:2]:
        encoding = "utf-16-be" if data[0] == 0 else "utf-16-le"
    if encoding:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError as e:
            raise ImportError_("The CSV file couldn't be read. Save it as CSV UTF-8.") from e
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")  # Excel "CSV" on Windows


def _read_csv(data: bytes) -> Iterator[list[str]]:
    text = _decode(data).replace("\x00", "")
    sample = text[:4096]
    try:
        dialect: Any = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    try:
        for row in csv.reader(io.StringIO(text), dialect):
            yield [c.strip() for c in row]
    except csv.Error as e:
        raise ImportError_(f"The CSV file is malformed: {e}") from e


def _read_xlsx(data: bytes) -> Iterator[list[str]]:
    from openpyxl import load_workbook  # type: ignore[import-untyped]  # noqa: PLC0415
    from openpyxl.utils.exceptions import (  # type: ignore[import-untyped]  # noqa: PLC0415
        InvalidFileException,
    )

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:  # XLSX is a ZIP: refuse zip bombs
            if sum(i.file_size for i in zf.infolist()) > MAX_XLSX_UNPACKED:
                raise ImportError_("The Excel file is too large once opened. Save it as CSV.")
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except (InvalidFileException, zipfile.BadZipFile, OSError, KeyError, ValueError) as e:
        raise ImportError_("The Excel file couldn't be opened.") from e
    try:
        sheet = wb.worksheets[0]
        for row in sheet.iter_rows(values_only=True):
            yield [_cell(v) for v in row]
    finally:
        wb.close()


# ---------- mapping and validation ----------

_HINTS: dict[str, tuple[str, ...]] = {
    "phone": ("phone", "mobile", "number", "contact no", "cell", "whatsapp", "msisdn"),
    "name": ("name", "full name", "customer", "lead"),
    "email": ("email", "e-mail", "mail"),
    "language": ("language", "lang"),
    "timezone": ("timezone", "time zone", "tz"),
    "tags": ("tags", "tag", "labels", "segment"),
    "consent_captured_at": ("consent date", "consent_at", "opt-in date", "consented at"),
}


def suggest_mapping(columns: Sequence[str]) -> ColumnMapping | None:
    used: set[str] = set()
    fields: dict[str, str] = {}
    for target, hints in _HINTS.items():
        for col in columns:
            name = col.lower().strip()
            if col not in used and any(name == h or h in name for h in hints):
                fields[target] = col
                used.add(col)
                break
    if "phone" not in fields:
        return None
    return ColumnMapping(fields=fields)


@dataclass
class Row:
    number: int  # as Excel shows it: the header is row 1
    values: dict[str, Any] = field(default_factory=dict)
    custom: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    action: str = "create"  # create | update | skip | error


def validate_rows(
    columns: Sequence[str], rows: Sequence[Sequence[str]], mapping: ColumnMapping
) -> list[Row]:
    index = {c: i for i, c in enumerate(columns)}
    missing = [
        c for c in [*mapping.fields.values(), *mapping.custom_fields.values()] if c not in index
    ]
    if missing:
        raise ImportError_(f"Columns not in the file: {', '.join(missing)}")
    seen: dict[str, int] = {}
    out: list[Row] = []
    for n, raw in enumerate(rows, start=2):
        row = Row(number=raw.number if isinstance(raw, Line) else n)
        get = {t: raw[index[c]].strip() for t, c in mapping.fields.items()}
        _check_phone(row, get["phone"], seen)
        row.values["name"] = get.get("name", "")[:200]
        _check_optional(row, get)
        custom = {k: raw[index[c]].strip() for k, c in mapping.custom_fields.items()}
        try:
            row.custom = clean_custom_fields({k: v for k, v in custom.items() if v})
        except ValueError as e:
            row.errors.append(str(e))
        if row.errors:
            row.action = "error"
        out.append(row)
    return out


def _check_phone(row: Row, raw: str, seen: dict[str, int]) -> None:
    try:
        phone = normalize_in(raw)
    except InvalidPhone as e:
        row.errors.append(str(e))
        return
    if phone in seen:
        row.errors.append(f"Same number as row {seen[phone]}")
    else:
        seen[phone] = row.number
    row.values["phone"] = phone


def _check_optional(row: Row, get: dict[str, str]) -> None:  # noqa: PLR0912  (one per column)
    if email := get.get("email"):
        if _EMAIL.match(email) and len(email) <= 320:
            row.values["email"] = email.lower()
        else:
            row.errors.append("Email address is not valid")
    if lang_raw := get.get("language"):
        if lang := _normalise_language(lang_raw):
            row.values["language"] = lang
        else:
            row.errors.append(
                "We don't know this language. Write English, Hindi, Telugu, Tamil, Kannada, "
                "Malayalam, Bengali, Marathi, Gujarati, Punjabi or Odia"
            )
    if tz := get.get("timezone"):
        try:
            row.values["timezone"] = check_timezone(tz)
        except ValueError:
            row.errors.append("Unknown time zone")
    if tags := get.get("tags"):
        try:
            row.tags = clean_tags(re.split(r"[;,|]", tags))
        except ValueError as e:
            row.errors.append(str(e))
    if captured := get.get("consent_captured_at"):
        try:
            at = _date(captured)
        except ValueError:
            row.errors.append("Consent date must be like 29-11-2026, 29/11/2026 or 2026-11-29")
        else:
            row.values["consent_captured_at"] = at if at.tzinfo else at.replace(tzinfo=INDIA)


def _date(text: str) -> datetime:
    """2026-11-29 (with or without a time), or the Indian way: day, month, year."""
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        day_first = text.replace("/", "-")
        return datetime.strptime(  # the caller sets the zone
            day_first, "%d-%m-%Y %H:%M" if ":" in day_first else "%d-%m-%Y"
        )


_LANG_NAMES = {
    "english": "en-IN", "en": "en-IN", "hindi": "hi-IN", "hi": "hi-IN", "telugu": "te-IN",
    "te": "te-IN", "tamil": "ta-IN", "ta": "ta-IN", "kannada": "kn-IN", "kn": "kn-IN",
    "malayalam": "ml-IN", "ml": "ml-IN", "marathi": "mr-IN", "mr": "mr-IN", "bengali": "bn-IN",
    "bn": "bn-IN", "gujarati": "gu-IN", "gu": "gu-IN",
    "bangla": "bn-IN", "punjabi": "pa-IN", "panjabi": "pa-IN", "pa": "pa-IN",
    "odia": "od-IN", "oriya": "od-IN", "od": "od-IN", "or": "od-IN",
}  # fmt: skip


def _normalise_language(value: str) -> str | None:
    v = value.strip()
    if _LANG.match(v):
        return v
    if re.match(r"^[a-z]{2}-in$", v.lower()):
        return v[:2].lower() + "-IN"
    return _LANG_NAMES.get(v.lower())


async def classify(
    session: AsyncSession, organization_id: uuid.UUID, rows: list[Row], on_duplicate: str
) -> None:
    """Set each valid row's action against the database: create, update or skip."""
    phones = [r.values["phone"] for r in rows if r.action != "error"]
    blocked = await suppressed_phones(session, organization_id, phones)
    existing: set[str] = set()
    for i in range(0, len(phones), 1000):
        chunk = phones[i : i + 1000]
        existing |= {
            p
            for p in (
                await session.execute(
                    select(Contact.phone_e164).where(
                        Contact.organization_id == organization_id,
                        Contact.phone_e164.in_(chunk),
                        Contact.deleted_at.is_(None),
                    )
                )
            ).scalars()
            if p
        }
    for r in rows:
        if r.action == "error":
            continue
        phone = r.values["phone"]
        if phone in blocked:
            r.action, r.errors = "skip", ["On the suppression list (opted out or erased)"]
        elif phone in existing:
            r.action = "update" if on_duplicate == "update" else "skip"
            if r.action == "skip":
                r.errors = ["Already a contact (skipped)"]


def summarise(rows: Sequence[Row]) -> dict[str, int]:
    counts = {"total": len(rows), "create": 0, "update": 0, "skip": 0, "error": 0}
    for r in rows:
        counts[r.action] += 1
    return counts


def preview_rows(rows: Sequence[Row], limit: int = PREVIEW_ROWS) -> list[dict[str, Any]]:
    """Problem rows first, then the rest, so the wizard shows what needs fixing."""
    ordered = sorted(rows, key=lambda r: (r.action not in ("error", "skip"), r.number))
    return [
        {
            "row": r.number,
            "action": r.action,
            "phone": r.values.get("phone"),
            "name": r.values.get("name", ""),
            "tags": r.tags,
            "errors": r.errors,
        }
        for r in ordered[:limit]
    ]


def _safe(cell: str) -> str:
    """Spreadsheet formula injection: never let a cell start a formula."""
    return f"'{cell}" if cell[:1] in ("=", "+", "-", "@", "\t", "\r") else cell


def error_report(
    columns: Sequence[str],
    raw: Sequence[Sequence[str]],
    rows: Sequence[Row],
    erased: Container[str] = (),
) -> bytes:
    """`erased`: numbers of people whose data was deleted; their cells stay out of the report."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["row", "result", "problem", *columns])
    for r, cells in zip(rows, raw, strict=True):
        if r.errors and r.values.get("phone") in erased:
            writer.writerow([r.number, r.action, "This person's data was deleted"])
        elif r.errors:
            writer.writerow([r.number, r.action, "; ".join(r.errors), *[_safe(c) for c in cells]])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM so Excel reads UTF-8


# ---------- the import job ----------


async def run_import(
    sessionmaker: async_sessionmaker[AsyncSession],
    storage: ObjectStorage,
    settings: ApiSettings,
    *,
    organization_id: uuid.UUID,
    import_id: uuid.UUID,
) -> str:
    """Import every valid row. Idempotent: a redelivered task re-reads the file and existing
    numbers are matched by phone, so nothing is created twice."""
    async with sessionmaker() as session:
        await set_tenant(session, org_id=organization_id)
        imp = (
            await session.execute(
                select(ContactImport).where(ContactImport.id == import_id).with_for_update()
            )
        ).scalar_one_or_none()
        if imp is None or imp.status not in ("importing",):
            return "skipped"
        key, fmt, options_raw, actor = imp.s3_key, imp.file_format, imp.options, imp.created_by
        await _touch(session, import_id)
        await session.commit()

    try:
        options = ImportOptions.model_validate(options_raw)
        data = await asyncio.to_thread(storage.get_bytes, key)
        columns, raw = read_table(data, fmt, settings.contact_import_max_rows)
        rows = validate_rows(columns, raw, options.mapping)
    except (ImportError_, ValidationError, StorageError) as e:
        message = (
            str(e) if isinstance(e, ImportError_) else "The file couldn't be read. Upload it again."
        )
        return await _finish(sessionmaker, storage, organization_id, import_id, failed=message)

    async with sessionmaker() as session:
        await set_tenant(session, org_id=organization_id)
        await classify(session, organization_id, rows, options.on_duplicate)
    work = [r for r in rows if r.action in ("create", "update")]
    for i in range(0, len(work), BATCH):
        async with sessionmaker() as session:
            await set_tenant(session, org_id=organization_id)
            await _apply_batch(
                session,
                organization_id,
                work[i : i + BATCH],
                import_id=import_id,
                actor=actor,
                options=options,
                settings=settings,
            )
            await _touch(session, import_id)  # still working: the repair pass leaves it alone
            await session.commit()

    async with sessionmaker() as session:
        await set_tenant(session, org_id=organization_id)
        erased = await erased_phones(session, organization_id)
    report = error_report(columns, raw, rows, erased)
    counts = summarise(rows)
    report_key = None
    if any(r.errors for r in rows):  # also a contact made without its (too old) consent
        report_key = f"orgs/{organization_id}/contact-imports/{import_id}/errors.csv"
        await asyncio.to_thread(storage.put_bytes, report_key, report, "text/csv; charset=utf-8")
    return await _finish(
        sessionmaker, storage, organization_id, import_id, counts=counts, report_key=report_key
    )


async def _apply_batch(
    session: AsyncSession,
    organization_id: uuid.UUID,
    rows: Sequence[Row],
    *,
    import_id: uuid.UUID,
    actor: uuid.UUID | None,
    options: ImportOptions,
    settings: ApiSettings,
) -> None:
    phones = [r.values["phone"] for r in rows]
    by_phone = {
        c.phone_e164: c
        for c in (
            await session.execute(
                select(Contact)
                .where(
                    Contact.organization_id == organization_id,
                    Contact.phone_e164.in_(phones),
                    Contact.deleted_at.is_(None),
                )
                .with_for_update()
            )
        ).scalars()
    }
    blocked = await suppressed_phones(session, organization_id, phones)  # re-check: may change
    touched: list[tuple[Contact, Row]] = []
    for r in rows:
        phone = r.values["phone"]
        if phone in blocked:
            r.action, r.errors = "skip", ["On the suppression list (opted out or erased)"]
            continue
        contact = by_phone.get(phone)
        if contact is None:
            contact = Contact(
                id=uuid.uuid4(),
                organization_id=organization_id,
                phone_e164=phone,
                name=r.values.get("name", ""),
                email=r.values.get("email"),
                language=r.values.get("language", "en-IN"),
                timezone=r.values.get("timezone", "Asia/Kolkata"),
                custom_fields=r.custom,
                source="import",
                import_id=import_id,
                created_by=actor,
            )
            session.add(contact)
            by_phone[phone] = contact
            r.action = "create"
        elif options.on_duplicate == "update":
            if contact.status == "erased":
                continue
            for k in ("name", "email", "language", "timezone"):
                if r.values.get(k):
                    setattr(contact, k, r.values[k])
            contact.custom_fields = {**contact.custom_fields, **r.custom}
            contact.updated_at = datetime.now(UTC)
            r.action = "update"
        else:
            r.action, r.errors = "skip", ["Already a contact (skipped)"]
            continue
        touched.append((contact, r))
    await session.flush()

    current_tags = await tags_for(session, [c.id for c, _ in touched])
    for contact, r in touched:
        # All three lists are clean already. When they are too many together, the row's go first.
        have = current_tags.get(contact.id, [])
        both = list(dict.fromkeys([*have, *options.tags, *r.tags]))
        wanted, left_out = both[:MAX_TAGS], both[MAX_TAGS:]
        if left_out:
            r.errors.append(f"At most {MAX_TAGS} tags per contact. Left out: {', '.join(left_out)}")
        if wanted != current_tags.get(contact.id, []):
            await set_tags(session, organization_id, contact.id, wanted)

    if options.consent is not None:
        await _add_import_consents(
            session,
            organization_id,
            touched,
            import_id=import_id,
            actor=actor,
            consent=options.consent,
            settings=settings,
        )


async def _add_import_consents(
    session: AsyncSession,
    organization_id: uuid.UUID,
    touched: Sequence[tuple[Contact, Row]],
    *,
    import_id: uuid.UUID,
    actor: uuid.UUID | None,
    consent: ImportConsent,
    settings: ApiSettings,
) -> None:
    evidence = f"import {import_id}: {consent.evidence_ref}"[:500]
    ids = [c.id for c, _ in touched if c.status == "active"]
    if not ids:
        return
    already = set(
        (
            await session.execute(
                select(ConsentRecord.contact_id).where(
                    ConsentRecord.contact_id.in_(ids),
                    ConsentRecord.purpose == consent.purpose,
                    ConsentRecord.evidence_ref == evidence,
                )
            )
        ).scalars()
    )
    now = datetime.now(UTC)
    for contact, r in touched:
        if contact.id in already or contact.status != "active":
            continue
        captured = min(r.values.get("consent_captured_at") or now, now)
        expires = consent_expiry(settings, consent.purpose, captured)
        if expires <= now:
            r.errors.append("Consent date is too old: the consent has already expired")
            continue
        session.add(
            ConsentRecord(
                organization_id=organization_id,
                contact_id=contact.id,
                purpose=consent.purpose,
                source=consent.source,
                captured_at=captured,
                expires_at=expires,
                evidence_ref=evidence,
                dlt_registered=consent.dlt_registered,
                created_by=actor,
            )
        )


async def _touch(session: AsyncSession, import_id: uuid.UUID) -> None:
    await session.execute(
        update(ContactImport)
        .where(ContactImport.id == import_id)
        .values(updated_at=datetime.now(UTC))
        .execution_options(synchronize_session=False)
    )


async def _finish(
    sessionmaker: async_sessionmaker[AsyncSession],
    storage: ObjectStorage,
    organization_id: uuid.UUID,
    import_id: uuid.UUID,
    *,
    failed: str | None = None,
    counts: dict[str, int] | None = None,
    report_key: str | None = None,
) -> str:
    async with sessionmaker() as session:
        await set_tenant(session, org_id=organization_id)
        imp = await session.get(ContactImport, import_id, with_for_update=True)
        if imp is None or imp.status != "importing":
            return "skipped"  # another worker finished the same import
        imp.completed_at = datetime.now(UTC)
        if failed is not None:
            imp.status, imp.error = "failed", failed
        else:
            c = counts or {}
            imp.status = "completed"
            imp.rows_total = c.get("total", 0)
            imp.rows_created, imp.rows_updated = c.get("create", 0), c.get("update", 0)
            imp.rows_skipped, imp.rows_failed = c.get("skip", 0), c.get("error", 0)
            imp.error_report_s3_key = report_key
        record(
            session,
            action=actions.IMPORT_COMPLETED,
            entity_type="contact_import",
            entity_id=imp.id,
            organization_id=organization_id,
            actor_user_id=imp.created_by,
            after={"status": imp.status, **(counts or {}), "error": failed},
        )
        status = imp.status
        await session.commit()
    try:
        await asyncio.to_thread(storage.delete, imp.s3_key)
    except Exception:  # the hourly clean-up (import_files.py) tries again
        log.warning("import file not deleted yet", extra={"import_id": str(import_id)})
        return status
    async with sessionmaker() as session:
        await set_tenant(session, org_id=organization_id)
        await session.execute(
            update(ContactImport)
            .where(ContactImport.id == import_id)
            .values(file_deleted_at=datetime.now(UTC))
        )
        await session.commit()
    return status
