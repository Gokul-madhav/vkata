"""Contact import wizard: upload -> mapping -> preview -> confirm -> background job -> report."""

from __future__ import annotations

import csv
import io
from typing import Any

import httpx
import pytest
from openpyxl import Workbook  # type: ignore[import-untyped]
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.common.storage import ObjectStorage
from app.common.tasks import RecordingTaskQueue
from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.modules.contacts.imports import ImportError_, error_report, read_table, run_import
from app.tests.conftest import Factory
from app.tests.phase4 import API, Org, contact, mobile, ready_org

pytestmark = pytest.mark.usefixtures("clean")

CSV = (
    "Mobile,Full Name,Email,Tags,City\n"
    "98765 00001,Asha,asha@example.com,hot;vip,Pune\n"
    "+91 98765 00002,Ravi,not-an-email,,Hyderabad\n"
    "12345,Broken,,,\n"
    "9876500001,Duplicate of row 1,,,\n"
    "98765 00003,Already here,,,Chennai\n"
    "98765 00004,Opted out,,,\n"
    ",,,,\n"
    '98765 00005,=HYPERLINK("http://x"),,,\n'
)
MAPPING: dict[str, Any] = {
    "fields": {"phone": "Mobile", "name": "Full Name", "email": "Email", "tags": "Tags"},
    "custom_fields": {"city": "City"},
}


async def upload(
    client: httpx.AsyncClient, org: Org, data: bytes, name: str = "leads.csv"
) -> dict[str, Any]:
    r = await client.post(
        f"{API}/contact-imports", files={"file": (name, data, "text/csv")}, headers=org.h
    )
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


async def prepared(client: httpx.AsyncClient, factory: Factory) -> Org:
    org = await ready_org(client, factory)
    await contact(client, org, "+919876500003", purpose=None)
    await client.post(f"{API}/suppressions", json={"phone": "9876500004"}, headers=org.h)
    return org


async def test_upload_suggests_a_mapping(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await prepared(client, factory)
    imp = await upload(client, org, CSV.encode())
    assert imp["columns"] == ["Mobile", "Full Name", "Email", "Tags", "City"]
    assert imp["rows_total"] == 7  # the blank line is ignored
    assert imp["suggested_mapping"]["fields"] == {
        "phone": "Mobile",
        "name": "Full Name",
        "email": "Email",
        "tags": "Tags",
    }
    assert imp["sample"][0][:2] == ["98765 00001", "Asha"]


async def test_preview_reports_every_row_problem_without_writing(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org = await prepared(client, factory)
    imp = await upload(client, org, CSV.encode())
    r = await client.post(
        f"{API}/contact-imports/{imp['id']}/preview", json={"mapping": MAPPING}, headers=org.h
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["counts"] == {"total": 7, "create": 2, "update": 0, "skip": 2, "error": 3}
    problems = {row["row"]: row["errors"] for row in body["rows"] if row["errors"]}
    assert problems[3] == ["Email address is not valid"]
    assert problems[4] == ["This number has 5 digits. An Indian mobile number has 10."]
    assert problems[5] == ["Same number as row 2"]
    assert problems[6] == ["Already a contact (skipped)"]
    assert problems[7] == ["On the suppression list (opted out or erased)"]
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM contacts"))).scalar_one() == 1


async def test_preview_with_update_and_bad_mapping(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org = await prepared(client, factory)
    imp = await upload(client, org, CSV.encode())
    url = f"{API}/contact-imports/{imp['id']}/preview"
    r = await client.post(url, json={"mapping": MAPPING, "on_duplicate": "update"}, headers=org.h)
    assert r.json()["counts"]["update"] == 1
    r = await client.post(url, json={"mapping": {"fields": {"name": "Full Name"}}}, headers=org.h)
    assert r.status_code == 422  # no phone column
    r = await client.post(url, json={"mapping": {"fields": {"phone": "Nope"}}}, headers=org.h)
    assert r.status_code == 422 and "Nope" in r.text


async def test_confirm_queues_the_import_once(
    client: httpx.AsyncClient, factory: Factory, tasks: RecordingTaskQueue
) -> None:
    org = await prepared(client, factory)
    imp = await upload(client, org, CSV.encode())
    options = {"mapping": MAPPING, "tags": ["Diwali 2026"]}
    url = f"{API}/contact-imports/{imp['id']}/confirm"
    first = await client.post(url, json=options, headers=org.h)
    assert first.status_code == 202 and first.json()["status"] == "importing"
    retry = await client.post(url, json=options, headers=org.h)
    assert retry.status_code == 202
    assert tasks.sent == [("contacts.import_file", (str(org.id), imp["id"]))]
    changed = await client.post(url, json={**options, "tags": []}, headers=org.h)
    assert changed.status_code == 409


async def test_import_job_creates_contacts_consent_and_an_error_report(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    storage: ObjectStorage,
    settings: ApiSettings,
) -> None:
    org = await prepared(client, factory)
    imp = await upload(client, org, CSV.encode())
    options = {
        "mapping": MAPPING,
        "tags": ["Diwali 2026"],
        "consent": {"purpose": "service", "source": "web_form", "evidence_ref": "site form"},
    }
    await client.post(f"{API}/contact-imports/{imp['id']}/confirm", json=options, headers=org.h)
    sessionmaker = create_sessionmaker(app_engine)
    status = await run_import(
        sessionmaker, storage, settings, organization_id=org.id, import_id=imp["id"]
    )
    assert status == "completed"
    done = (await client.get(f"{API}/contact-imports/{imp['id']}", headers=org.h)).json()
    assert (done["rows_created"], done["rows_skipped"], done["rows_failed"]) == (2, 2, 3)
    assert done["has_error_report"] is True
    people = (await client.get(f"{API}/contacts?tag=diwali 2026", headers=org.h)).json()["items"]
    by_phone = {p["phone_e164"]: p for p in people}
    assert set(by_phone) == {"+919876500001", "+919876500005"}
    asha = by_phone["+919876500001"]
    assert asha["tags"] == ["diwali 2026", "hot", "vip"]
    assert asha["consent_purposes"] == ["service"]
    detail = (await client.get(f"{API}/contacts/{asha['id']}", headers=org.h)).json()
    assert detail["custom_fields"] == {"city": "Pune"} and detail["source"] == "import"
    assert detail["consents"][0]["evidence_ref"].endswith("site form")

    # Error report: one line per problem row; a cell starting a formula is neutralised.
    r = await client.get(f"{API}/contact-imports/{imp['id']}/errors.csv", headers=org.h)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0][:3] == ["row", "result", "problem"]
    assert [x[0] for x in rows[1:]] == ["3", "4", "5", "6", "7"]

    # The file is gone, and the wizard says so.
    key = f"orgs/{org.id}/contact-imports/{imp['id']}"
    assert not storage.exists(f"{key}/source.csv") and storage.exists(f"{key}/errors.csv")
    r = await client.post(
        f"{API}/contact-imports/{imp['id']}/preview", json={"mapping": MAPPING}, headers=org.h
    )
    assert r.status_code == 410 and "Upload it again" in r.json()["error"]["message"]

    # Running the job again (a redelivered task) creates nothing new.
    storage.put_bytes(f"{key}/source.csv", CSV.encode())
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE contact_imports SET status = 'importing' WHERE id = :i"), {"i": imp["id"]}
        )
    await run_import(sessionmaker, storage, settings, organization_id=org.id, import_id=imp["id"])
    async with engine.connect() as conn:
        contacts = (await conn.execute(text("SELECT count(*) FROM contacts"))).scalar_one()
        consents = (
            await conn.execute(text("SELECT count(*) FROM contact_consent_records"))
        ).scalar_one()
    assert contacts == 3 and consents == 2


async def test_import_says_what_it_left_out(
    client: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    storage: ObjectStorage,
    settings: ApiSettings,
) -> None:
    """A consent that is too old, and more tags than fit; the file has a Telugu name."""
    org = await prepared(client, factory)
    tags = ";".join(f"t{n:02d}" for n in range(20))
    data = f"phone,tags,when\n98765 00031,a,2010-12-01\n98765 00032,{tags},\n"
    r = await client.post(
        f"{API}/contact-imports",
        files={"file": ("సంప్రదింపులు.csv", data.encode(), "text/csv")},
        headers=org.h,
    )
    url = f"{API}/contact-imports/{r.json()['id']}"
    fields = {"phone": "phone", "tags": "tags", "consent_captured_at": "when"}
    options = {
        "mapping": {"fields": fields},
        "tags": ["diwali"],
        "consent": {"purpose": "service", "source": "web_form", "evidence_ref": "site form"},
    }
    await client.post(f"{url}/confirm", json=options, headers=org.h)
    status = await run_import(
        create_sessionmaker(app_engine),
        storage,
        settings,
        organization_id=org.id,
        import_id=r.json()["id"],
    )
    assert status == "completed"
    done = (await client.get(url, headers=org.h)).json()
    assert done["rows_created"] == 2 and done["has_error_report"] is True
    people = (await client.get(f"{API}/contacts?tag=diwali", headers=org.h)).json()["items"]
    assert sorted(len(p["tags"]) for p in people) == [2, 20]
    r = await client.get(f"{url}/errors.csv", headers=org.h)
    assert r.status_code == 200 and "filename*=UTF-8''%E0%B0" in r.headers["content-disposition"]
    report = r.content.decode("utf-8-sig")
    assert "the consent has already expired" in report and "Left out: t19" in report


def test_error_report_neutralises_formulas() -> None:
    from app.modules.contacts.imports import Row  # noqa: PLC0415

    report = error_report(
        ["Mobile", "Name"],
        [["1", "=cmd|' /C calc'!A0"]],
        [Row(number=2, errors=["Not a valid Indian phone number."], action="error")],
    ).decode("utf-8-sig")
    assert "'=cmd" in report


def test_an_unknown_language_says_which_ones_we_know() -> None:
    from app.modules.contacts.imports import Row, _check_optional  # noqa: PLC0415

    row = Row(number=2)
    _check_optional(row, {"language": "Klingon"})
    names = (
        "English, Hindi, Telugu, Tamil, Kannada, Malayalam, Bengali, Marathi, Gujarati, "
        "Punjabi or Odia"
    )
    assert row.errors == [f"We don't know this language. Write {names}"]
    for name in names.replace(" or", ",").split(", "):  # everything it offers is accepted
        listed = Row(number=9)
        _check_optional(listed, {"language": name})
        assert listed.errors == []
    good = Row(number=3)
    _check_optional(good, {"language": "telugu"})
    assert good.errors == [] and good.values["language"] == "te-IN"


def test_xlsx_numbers_are_read_as_phone_numbers() -> None:
    wb = Workbook()
    ws = wb.active
    ws.append(["Phone", "Name"])
    ws.append([9876500001, "Asha"])  # Excel stores this as a number
    ws.append([None, None])
    buf = io.BytesIO()
    wb.save(buf)
    columns, rows = read_table(buf.getvalue(), "xlsx", 100)
    assert columns == ["Phone", "Name"] and rows == [["9876500001", "Asha"]]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "empty"),
        (b"Phone,Phone\n1,2\n", "same name"),
        (b"Phone\n", "no rows"),
    ],
)
def test_unreadable_tables(data: bytes, message: str) -> None:
    with pytest.raises(ImportError_, match=message):
        read_table(data, "csv", 100)


def test_row_limit() -> None:
    data = ("Phone\n" + "\n".join(str(9876500000 + i) for i in range(11))).encode()
    with pytest.raises(ImportError_, match="more than 10"):
        read_table(data, "csv", 10)


def test_semicolon_csv_from_excel_is_understood() -> None:
    columns, rows = read_table("Phone;Name\n9876500001;Asha\n".encode("cp1252"), "csv", 10)
    assert columns == ["Phone", "Name"] and rows == [["9876500001", "Asha"]]


async def test_upload_rejects_wrong_types_and_big_files(
    client: httpx.AsyncClient, factory: Factory, settings: ApiSettings
) -> None:
    org = await ready_org(client, factory)
    r = await client.post(
        f"{API}/contact-imports",
        files={"file": ("x.pdf", b"%PDF", "application/pdf")},
        headers=org.h,
    )
    assert r.status_code == 415
    big = b"Phone\n" + b"9876500001\n" * (settings.contact_import_max_mb * 1024 * 1024 // 11 + 10)
    r = await client.post(
        f"{API}/contact-imports", files={"file": ("big.csv", big, "text/csv")}, headers=org.h
    )
    assert r.status_code == 413


async def test_other_org_cannot_see_an_import(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await ready_org(client, factory)
    imp = await upload(client, org, f"Phone\n{mobile(1)}\n".encode())
    other = await ready_org(client, factory)
    r = await client.get(f"{API}/contact-imports/{imp['id']}", headers=other.h)
    assert r.status_code == 404
