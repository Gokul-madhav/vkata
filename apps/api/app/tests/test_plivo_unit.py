"""Phase 5 pure units: Plivo V3 signatures, callback parsing and hangup mapping, our signed
callback URLs and voice session tokens, Answer XML, the Plivo REST client (mocked HTTP) and
the dial allow-list."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import uuid
import xml.etree.ElementTree as ET
from decimal import Decimal
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.core.settings import ApiSettings
from app.modules.telephony.base import DialRequest, ProviderError
from app.modules.telephony.callbacks import (
    callback_url,
    session_token,
    verify_callback,
    verify_session_token,
)
from app.modules.telephony.factory import AllowlistedProvider, create_provider
from app.modules.telephony.fake import FakeProvider
from app.modules.telephony.plivo import xml
from app.modules.telephony.plivo.events import hangup_status, parse
from app.modules.telephony.plivo.provider import PlivoProvider
from app.modules.telephony.plivo.signature import (
    compute_signature,
    signed_string,
    validate_v3_signature,
)

TOKEN = "test-auth-token-0123456789"
ORG, CALL = uuid.uuid4(), uuid.uuid4()


def plivo_settings(**over: Any) -> ApiSettings:
    base: dict[str, Any] = {
        "environment": "test",
        "telephony_provider": "plivo",
        "plivo_auth_id": "MATESTAUTHID",
        "plivo_auth_token": SecretStr(TOKEN),
        "public_api_url": "https://api.example.test",
        "public_voice_ws_url": "wss://voice.example.test",
        "internal_service_secret": SecretStr("x" * 40),
    }
    base.update(over)
    return ApiSettings(**base)


# ---------- signature V3 ----------


def _manual(message: str) -> str:
    return base64.b64encode(
        hmac.new(TOKEN.encode(), message.encode(), hashlib.sha256).digest()
    ).decode()


def test_post_signature_follows_the_documented_construction() -> None:
    url = "https://example.com/abcd?foo=bar"
    params = {"To": "+15555555555", "CallUuid": "4vb", "From": "+15551111111", "Digits": "1234"}
    # Doc example shape: URL, ".", then params sorted by name, name+value, no separators.
    expected = (
        "https://example.com/abcd?foo=bar.CallUuid4vbDigits1234From+15551111111To+15555555555"
    )
    assert signed_string("POST", url, params) == expected
    assert compute_signature(TOKEN, "POST", url, "nonce1", params) == _manual(expected + ".nonce1")


def test_query_is_sorted_and_post_without_query_gets_a_question_mark() -> None:
    assert (
        signed_string("POST", "https://x.test/p?b=2&a=1", {"K": "v"})
        == "https://x.test/p?a=1&b=2.Kv"
    )
    assert signed_string("POST", "https://x.test/p", {"K": "v"}) == "https://x.test/p?Kv"
    assert signed_string("GET", "https://x.test/p?b=2", {"a": "1"}) == "https://x.test/p?a=1&b=2"
    assert signed_string("POST", "https://x.test/p", {"K": ["b", "a"]}) == "https://x.test/p?KaKb"


def test_validation_accepts_any_listed_signature_and_rejects_tampering() -> None:
    url, params = "https://api.example.test/cb?c=1", {"CallUUID": "u1", "CallStatus": "completed"}
    good = compute_signature(TOKEN, "POST", url, "n", params)
    ok: dict[str, Any] = {
        "method": "POST",
        "uri": url,
        "nonce": "n",
        "auth_token": TOKEN,
        "params": params,
    }
    assert validate_v3_signature(signature_header=good, **ok)
    assert validate_v3_signature(signature_header=f"bogus, {good}", **ok)  # rotated tokens
    assert not validate_v3_signature(signature_header=good, **{**ok, "nonce": "other"})
    assert not validate_v3_signature(
        signature_header=good, **{**ok, "params": {**params, "CallStatus": "busy"}}
    )
    assert not validate_v3_signature(signature_header=good, **{**ok, "uri": url + "&x=1"})
    assert not validate_v3_signature(signature_header=None, **ok)
    assert not validate_v3_signature(signature_header=good, **{**ok, "auth_token": ""})


# ---------- callback parsing ----------


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        (
            {"CallStatus": "completed", "HangupCause": "NORMAL_CLEARING", "AnswerTime": "x"},
            "completed",
        ),
        ({"CallStatus": "no-answer", "HangupCause": "NO_ANSWER"}, "no_answer"),
        ({"CallStatus": "completed", "HangupCauseName": "Ring Timeout Reached"}, "no_answer"),
        ({"CallStatus": "timeout"}, "no_answer"),
        ({"CallStatus": "busy", "HangupCause": "USER_BUSY"}, "busy"),
        ({"CallStatus": "completed", "HangupCauseName": "Busy Line"}, "busy"),
        ({"CallStatus": "failed", "HangupCause": "CALL_REJECTED"}, "failed"),
        ({"CallStatus": "completed", "HangupCause": "UNALLOCATED_NUMBER"}, "failed"),
        (
            {
                "CallStatus": "completed",
                "HangupCauseName": "Error Reaching Answer URL",
                "BillDuration": "6",
            },
            "failed",
        ),
        ({"CallStatus": "completed", "BillDuration": "60"}, "completed"),
    ],
)
def test_hangup_maps_to_our_terminal_status(payload: dict[str, str], status: str) -> None:
    event = parse("hangup", {"CallUUID": "u1", **payload})
    assert event.target_status == status


def test_hangup_carries_billing_and_dedupe_key() -> None:
    e = parse(
        "hangup",
        {
            "CallUUID": "u1",
            "RequestUUID": "r1",
            "CallStatus": "completed",
            "AnswerTime": "2026-11-30 10:00:05",
            "Duration": "42",
            "BillDuration": "60",
            "TotalCost": "0.40000",
            "HangupSource": "Callee",
        },
    )
    assert (e.dedupe_key, e.provider_call_id, e.provider_request_id) == ("hangup:u1", "u1", "r1")
    assert (e.duration_s, e.billed_duration_s, e.cost) == (42, 60, Decimal("0.40000"))
    assert e.answered and e.hangup_source == "Callee"


def test_ring_answer_stream_and_recording_events() -> None:
    assert parse("ring", {"CallUUID": "u"}).target_status == "ringing"
    assert parse("answer", {"CallUUID": "u"}).dedupe_key == "answer:u"
    started = parse("stream", {"CallUUID": "u", "StreamID": "s1", "Event": "started"})
    assert started.target_status == "in_progress" and started.dedupe_key == "stream:s1:started"
    assert parse("stream", {"StreamID": "s1", "Event": "stopped"}).target_status is None
    api_cb = parse(
        "recording",
        {
            "call_uuid": "u",
            "recording_id": "rec1",
            "record_url": "https://x",
            "recording_duration": "12",
        },
    )
    xml_cb = parse("recording", {"RecordingID": "rec1", "RecordUrl": "https://x"})
    assert api_cb.recording_id == xml_cb.recording_id == "rec1"
    assert api_cb.dedupe_key == "recording:rec1" and api_cb.recording_duration_s == 12
    # No id at all: still a stable key, so a retry dedupes.
    assert parse("ring", {"X": "1"}).dedupe_key == parse("ring", {"X": "1"}).dedupe_key


def test_record_api_callback_wrapped_in_response_json() -> None:
    """The shape a real call sent (2026-12-02): every field inside one `response` JSON."""
    inner = {
        "message": "record done",
        "api_id": "89ab9c0b",
        "call_uuid": "d4127bf5",
        "record_url": "https://aps1.media.plivo.com/v1/Account/MA/Recording/69b0.mp3",
        "recording_id": "69b0b7cc",
        "recording_duration_ms": "145760",
        "recording_duration": "145",
    }
    ev = parse("recording", {"c": "x", "o": "y", "s": "z", "response": json.dumps(inner)})
    assert ev.recording_id == "69b0b7cc" and ev.dedupe_key == "recording:69b0b7cc"
    assert ev.recording_url == inner["record_url"] and ev.recording_duration_s == 145
    assert ev.provider_call_id == "d4127bf5"
    # A broken `response` falls back to the form fields.
    assert parse("recording", {"response": "{not json", "RecordingID": "r"}).recording_id == "r"


def test_hangup_status_prefers_what_happened() -> None:
    assert hangup_status("completed", "NO_ANSWER", answered=True) == "completed"
    assert hangup_status(None, None, answered=False) == "failed"


# ---------- our signed URLs and tokens ----------


def test_callback_url_round_trip_and_tampering() -> None:
    s = plivo_settings()
    url = callback_url(s, "plivo", "hangup", ORG, CALL)
    assert url.startswith("https://api.example.test/api/v1/telephony/plivo/hangup?")
    q = dict(httpx.URL(url).params)
    assert verify_callback(s, q["o"], q["c"], q["s"]) == (ORG, CALL)
    assert verify_callback(s, q["o"], uuid.uuid4().hex, q["s"]) is None  # another call
    assert verify_callback(s, q["o"], q["c"], "0" * 32) is None
    assert verify_callback(s, None, q["c"], q["s"]) is None
    other = plivo_settings(internal_service_secret=SecretStr("y" * 40))
    assert verify_callback(other, q["o"], q["c"], q["s"]) is None
    with pytest.raises(ValueError, match="unknown callback"):
        callback_url(s, "plivo", "evil", ORG, CALL)


def test_session_token_is_alphanumeric_short_lived_and_bound() -> None:
    s = plivo_settings()
    token = session_token(s, ORG, CALL, now=1_000_000)
    assert token.isalnum() and len(f"t={token}") < 512  # Plivo extraHeaders limits
    vs = verify_session_token(s, token, now=1_000_000 + 60)
    assert vs is not None and (vs.organization_id, vs.call_id) == (ORG, CALL)
    assert verify_session_token(s, token, now=1_000_000 + s.voice_session_ttl_s + 1) is None
    flipped = token[:40] + ("0" if token[40] != "0" else "1") + token[41:]
    assert verify_session_token(s, flipped, now=1_000_000) is None
    assert verify_session_token(s, "abc", now=1_000_000) is None


# ---------- XML ----------


def test_stream_xml_has_the_verified_attributes_and_escapes() -> None:
    body = xml.stream_response(
        ws_url="wss://voice.example.test/ws/plivo",
        session_token="T0k3n",
        content_type="audio/x-mulaw;rate=8000",
        stream_timeout_s=360,
        status_callback_url="https://api.example.test/cb?o=1&c=2&s=3",
        speak_text="This is an AI assistant & this call is recorded.",
    )
    root = ET.fromstring(body.split("?>", 1)[1])  # noqa: S314  (our own output)
    speak, stream = list(root)
    assert speak.tag == "Speak" and speak.attrib == {"voice": "WOMAN", "language": "en-US"}
    assert speak.text == "This is an AI assistant & this call is recorded."
    assert stream.tag == "Stream" and stream.text == "wss://voice.example.test/ws/plivo"
    assert stream.attrib["bidirectional"] == "true" and stream.attrib["keepCallAlive"] == "true"
    assert stream.attrib["extraHeaders"] == "t=T0k3n"
    assert stream.attrib["statusCallbackUrl"] == "https://api.example.test/cb?o=1&c=2&s=3"
    assert "&amp;" in body  # escaped on the wire
    assert "<Hangup />" in xml.hangup_response()


# ---------- Plivo REST client ----------


def _provider(handler: Any) -> PlivoProvider:
    return PlivoProvider(
        plivo_settings(), httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )


REQ = DialRequest(
    call_id=CALL,
    organization_id=ORG,
    to_e164="+919800000001",
    from_e164="+918000000000",
    idempotency_key="call:x:1",
    time_limit_s=360,
    ring_timeout_s=30,
)


async def test_dial_sends_signed_callbacks_and_limits() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            201, json={"message": "call fired", "request_uuid": "r-1", "api_id": "a"}
        )

    result = await _provider(handler).dial(REQ)
    assert result.provider_request_id == "r-1" and result.provider_call_id is None
    req = seen[0]
    assert req.url == "https://api.plivo.com/v1/Account/MATESTAUTHID/Call/"
    assert req.headers["authorization"].startswith("Basic ")
    body = json.loads(req.content)
    assert body["from"] == "+918000000000" and body["to"] == "+919800000001"
    assert (body["time_limit"], body["ring_timeout"]) == (360, 30)
    for kind in ("answer", "ring", "hangup"):
        q = dict(httpx.URL(body[f"{kind}_url"]).params)
        assert verify_callback(plivo_settings(), q["o"], q["c"], q["s"]) == (ORG, CALL)
        assert body[f"{kind}_method"] == "POST"


@pytest.mark.parametrize(
    ("response", "retryable", "ambiguous"),
    [
        (httpx.Response(429, text="Too Many Requests"), True, False),
        (httpx.Response(403, json={"error": "Concurrency Limit Breached"}), True, False),
        (httpx.Response(400, json={"error": "invalid from number"}), False, False),
        (httpx.Response(502, text="bad gateway"), False, True),
    ],
)
async def test_dial_errors_are_classified(
    response: httpx.Response, retryable: bool, ambiguous: bool
) -> None:
    with pytest.raises(ProviderError) as e:
        await _provider(lambda _: response).dial(REQ)
    assert (e.value.retryable, e.value.ambiguous) == (retryable, ambiguous)
    assert "+919800000001" not in str(e.value)  # no phone numbers in errors


async def test_dial_timeout_after_sending_is_ambiguous_but_connect_error_is_retryable() -> None:
    def read_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ProviderError) as e:
        await _provider(read_timeout).dial(REQ)
    assert e.value.ambiguous and not e.value.retryable
    with pytest.raises(ProviderError) as e:
        await _provider(refused).dial(REQ)
    assert e.value.retryable and not e.value.ambiguous


async def test_get_call_live_ended_and_unknown() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        uuid_ = request.url.path.rstrip("/").rsplit("/", 1)[-1]
        live = request.url.params.get("status") == "live"
        if uuid_ == "live-1" and live:
            return httpx.Response(200, json={"call_status": "in-progress"})
        if uuid_ == "done-1" and not live:
            return httpx.Response(
                200,
                json={
                    "hangup_cause_name": "Busy Line",
                    "bill_duration": 0,
                    "answer_time": None,
                    "total_amount": "0.00000",
                    "hangup_source": "Callee",
                },
            )
        return httpx.Response(404, json={"error": "not found"})

    p = _provider(handler)
    assert (await p.get_call("live-1")).state == "live"
    ended = await p.get_call("done-1")
    assert (ended.state, ended.target_status, ended.cost) == ("ended", "busy", Decimal("0.00000"))
    assert (await p.get_call("nope")).state == "unknown"


async def test_hangup_and_record() -> None:
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        if request.method == "DELETE":
            return httpx.Response(204)
        assert json.loads(request.content)["callback_url"] == "https://cb"
        return httpx.Response(
            202, json={"recording_id": "rec-9", "url": "https://media", "api_id": "a"}
        )

    p = _provider(handler)
    await p.hangup("u1")
    started = await p.start_recording("u1", callback_url="https://cb", max_seconds=600)
    assert started.provider_recording_id == "rec-9"
    assert seen == [
        ("DELETE", "/v1/Account/MATESTAUTHID/Call/u1/"),
        ("POST", "/v1/Account/MATESTAUTHID/Call/u1/Record/"),
    ]


async def test_record_reply_without_an_id_is_not_an_error() -> None:
    # Seen on a real call: 200 with no recording_id; the callback names the recording.
    p = _provider(lambda _r: httpx.Response(200, json={"api_id": "a", "message": "ok"}))
    started = await p.start_recording("u1", callback_url="https://cb", max_seconds=600)
    assert started.provider_recording_id is None


def test_plivo_needs_credentials_and_a_public_url() -> None:
    with pytest.raises(RuntimeError, match="PLIVO_AUTH_ID"):
        PlivoProvider(plivo_settings(plivo_auth_id=""))
    with pytest.raises(RuntimeError, match="PUBLIC_API_URL"):
        PlivoProvider(plivo_settings(public_api_url=""))
    with pytest.raises(ValueError, match="https"):
        plivo_settings(environment="production", public_api_url="http://x")


# ---------- dial allow-list ----------


async def test_real_provider_needs_an_allowlist_outside_production() -> None:
    p = create_provider(plivo_settings())
    assert isinstance(p, AllowlistedProvider) and p.name == "plivo"
    with pytest.raises(ProviderError, match="DIAL_ALLOWLIST is empty"):
        await p.dial(REQ)


async def test_allowlist_only_lets_listed_numbers_through() -> None:
    inner = FakeProvider()
    p = AllowlistedProvider(inner, frozenset({"+919800000001"}), require=True)
    await p.dial(REQ)
    with pytest.raises(ProviderError, match="not in DIAL_ALLOWLIST"):
        await p.dial(DialRequest(**{**REQ.__dict__, "to_e164": "+919800000002"}))
    assert len(inner.dialled) == 1
    # The fake provider without an allow-list is returned as is.
    assert isinstance(create_provider(ApiSettings(environment="test")), FakeProvider)


async def test_approved_test_number_passes_the_local_guard() -> None:
    """An org test number (added in the app with consent) is dialled even when DIAL_ALLOWLIST
    is empty or doesn't list it; nothing else is."""
    inner = FakeProvider()
    p = AllowlistedProvider(inner, frozenset(), require=True)
    other = DialRequest(**{**REQ.__dict__, "to_e164": "+919800000002"})
    with pytest.raises(ProviderError, match="DIAL_ALLOWLIST is empty"):
        await p.dial(other)
    await p.dial(DialRequest(**{**other.__dict__, "approved_test_number": True}))
    assert [d.to_e164 for d in inner.dialled] == ["+919800000002"]
