"""Spike HTTP/WS server.

POST /answer   Plivo Answer URL -> <Stream bidirectional> XML
POST /hangup   Plivo hangup callback -> results/hangups.jsonl (duration, bill duration, cost)
WS   /ws       Plivo audio stream -> Pipecat pipeline
GET  /health   liveness
GET  /web      browser call page (talk to the agent from a laptop mic, no phone needed)
WS   /web/ws   browser audio stream -> the same Pipecat pipeline
GET  /web/recording/<id>  stereo WAV of a finished call (left caller, right agent)

All routes except /health require ?k=<SPIKE_SECRET> so a public ngrok URL
cannot be used by strangers to run up vendor bills.
(Production verifies Plivo V3 signatures instead.)
"""

from __future__ import annotations

import hmac
import json
import re
import time
import uuid
from pathlib import Path
from xml.sax.saxutils import escape

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket
from fastapi.responses import FileResponse, HTMLResponse, Response
from loguru import logger

from spike.config import (
    RESULTS_DIR,
    SPIKE_SECRET,
    CallConfig,
    default_config,
    env,
    make_lead,
    mask,
    with_overrides,
)

app = FastAPI(title="plivo-pipecat spike")
WEB_PAGE = Path(__file__).parent / "web" / "index.html"


def _check_secret(k: str | None) -> None:
    if not SPIKE_SECRET:
        raise HTTPException(500, "SPIKE_SECRET is not set")
    if not k or not hmac.compare_digest(k, SPIKE_SECRET):
        raise HTTPException(403, "bad secret")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.api_route("/answer", methods=["GET", "POST"])
async def answer(request: Request, k: str | None = None, c: str | None = None) -> Response:
    _check_secret(k)
    form = dict(await request.form()) if request.method == "POST" else dict(request.query_params)
    cfg = CallConfig.decode(c) if c else default_config()
    public_host = env("PUBLIC_HOST")
    if not public_host:
        raise HTTPException(500, "PUBLIC_HOST is not set")
    ws_url = f"wss://{public_host}/ws?k={SPIKE_SECRET}&c={cfg.encode()}"
    logger.info(
        f"answer call={form.get('CallUUID')} to={mask(str(form.get('To', '')))} combo={cfg.label}"
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<Response>\n'
        f'  <Stream bidirectional="true" keepCallAlive="true" contentType="{cfg.content_type}">'
        f"{escape(ws_url)}</Stream>\n</Response>"
    )
    return Response(content=xml, media_type="application/xml")


@app.post("/hangup")
async def hangup(request: Request, k: str | None = None) -> dict[str, str]:
    _check_secret(k)
    form = {key: str(v) for key, v in (await request.form()).items()}
    keep = (
        "CallUUID",
        "CallStatus",
        "Duration",
        "BillDuration",
        "TotalCost",
        "BillRate",
        "HangupCause",
        "HangupCauseName",
        "HangupSource",
        "StartTime",
        "AnswerTime",
        "EndTime",
    )
    record = {key: form[key] for key in keep if key in form}
    record["received_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    # Field names are what Plivo documents for hangup callbacks; anything else is kept
    # under "other_keys" (names only, no values) so we can verify the payload shape.
    record["other_keys"] = ",".join(sorted(set(form) - set(keep)))
    path = Path(RESULTS_DIR) / "hangups.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    logger.info(f"hangup {record}")
    return {"status": "ok"}


@app.websocket("/ws")
async def ws(websocket: WebSocket, k: str = Query(""), c: str = Query("")) -> None:
    if not SPIKE_SECRET or not hmac.compare_digest(k, SPIKE_SECRET):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        cfg = CallConfig.decode(c) if c else default_config()
        # Plivo sends a "start" event first; read until we get it.
        start: dict[str, object] = {}
        for _ in range(10):
            msg = json.loads(await websocket.receive_text())
            if msg.get("event") == "start":
                start = msg.get("start", {})
                break
        stream_id = str(start.get("streamId", ""))
        call_id = str(start.get("callId", ""))
        if not stream_id or not call_id:
            logger.error("no Plivo start event received")
            await websocket.close(code=1002)
            return
        logger.info(
            f"stream start call={call_id} stream={stream_id} "
            f"media={start.get('mediaFormat')} "
            f"extra_headers_present={bool(start.get('extra_headers'))}"
        )
        from spike.bot import run_call  # heavy import (torch/onnx) only when a call arrives

        await run_call(websocket, cfg, stream_id, call_id)
    except Exception:
        logger.exception("call failed")
        try:
            await websocket.close()
        except RuntimeError:
            pass


@app.get("/web")
async def web_page(k: str | None = None) -> HTMLResponse:
    _check_secret(k)
    return HTMLResponse(WEB_PAGE.read_text(encoding="utf-8"))


CALL_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")


@app.api_route("/web/recording/{call_id}", methods=["GET", "HEAD"])
async def web_recording(call_id: str, k: str | None = None) -> FileResponse:
    _check_secret(k)
    if not CALL_ID.fullmatch(call_id):
        raise HTTPException(400, "bad call id")
    from spike.bot import recording_path

    path = recording_path(call_id)
    if not path.is_file():
        raise HTTPException(404, "recording not ready yet")
    return FileResponse(path, media_type="audio/wav", filename=f"{call_id}.wav")


@app.websocket("/web/ws")
async def web_ws(
    websocket: WebSocket,
    k: str = Query(""),
    lang: str = Query("en"),
    llm: str = Query(""),
    model: str = Query(""),
    voice: str = Query(""),
    turn: str = Query(""),
    hp: str = Query("0"),
    agent: str = Query(""),
    name: str = Query(""),
    bhk: str = Query(""),
    area: str = Query(""),
    budget: str = Query(""),
) -> None:
    if not SPIKE_SECRET or not hmac.compare_digest(k, SPIKE_SECRET):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        cfg = with_overrides(
            default_config(),
            audio_format="web16k",
            language=lang,
            llm=llm,
            llm_model=model,
            voice=voice,
            turn=turn,
            agent=agent,
            lead=make_lead(name=name, bhk=bhk, area=area, budget=budget),
        )
    except ValueError as e:
        await websocket.send_text(json.dumps({"type": "error", "text": str(e)}))
        await websocket.close(code=1008)
        return
    call_id = f"web-{uuid.uuid4()}"
    mic_mode = "headphones, mic open" if hp == "1" else "speakers, mic muted while agent talks"
    logger.info(f"web call start call={call_id} combo={cfg.label} mic={mic_mode}")
    await websocket.send_text(
        json.dumps({"type": "started", "call_id": call_id, "combo": cfg.label})
    )
    try:
        from spike.bot import run_call

        await run_call(websocket, cfg, "web", call_id)
    except Exception:
        logger.exception("web call failed")
        try:
            await websocket.close()
        except RuntimeError:
            pass
