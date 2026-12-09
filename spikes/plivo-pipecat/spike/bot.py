"""One Pipecat pipeline per Plivo call.

transport.input -> STT -> user aggregator (Silero VAD) -> LLM (+end_call tool)
  -> TTS -> transport.output -> assistant aggregator
"""

from __future__ import annotations

import asyncio
import json
import time
import wave
from pathlib import Path
from typing import Any

from fastapi import WebSocket
from loguru import logger
from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
from pipecat.adapters.llm.schemas.tools_schema import ToolsSchema
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import (
    EndFrame,
    EndTaskFrame,
    OutputTransportMessageUrgentFrame,
    TTSSpeakFrame,
)
from pipecat.observers.user_bot_latency_observer import UserBotLatencyObserver
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.audio.audio_buffer_processor import AudioBufferProcessor
from pipecat.processors.frame_processor import FrameDirection
from pipecat.serializers.plivo import PlivoFrameSerializer
from pipecat.services.llm_service import FunctionCallParams
from pipecat.transports.websocket.fastapi import (
    FastAPIWebsocketParams,
    FastAPIWebsocketTransport,
)
from pipecat.turns.user_stop.speech_timeout_user_turn_stop_strategy import (
    SpeechTimeoutUserTurnStopStrategy,
)
from pipecat.turns.user_turn_strategies import UserTurnStrategies
from pipecat.workers.runner import WorkerRunner

from spike import realestate
from spike.config import (
    L16_BIG_ENDIAN,
    MAX_CALL_S,
    RESULTS_DIR,
    SILENCE_TIMEOUT_S,
    TURN_SPEECH_TIMEOUT_S,
    VAD_STOP_SECS,
    CallConfig,
    env,
)
from spike.metrics import TurnCsvWriter
from spike.prompts import PACKS, instruction_for, opening_for
from spike.providers import build_llm, build_stt, build_tts
from spike.serializers import PlivoL16FrameSerializer
from spike.web_serializer import WebPCMSerializer

END_CALL = FunctionSchema(
    name="end_call",
    description="Hang up the phone call. Call this only after you have said goodbye.",
    properties={
        "reason": {
            "type": "string",
            "enum": ["completed", "not_interested", "opt_out", "bad_time", "other"],
            "description": "Why the call is ending.",
        }
    },
    required=["reason"],
)


def fixed_speech(text: str, *, append_to_context: bool = True) -> TTSSpeakFrame:
    """Fixed (non-LLM) speech that an interruption cannot drop, e.g. the disclosure."""
    frame = TTSSpeakFrame(text=text, append_to_context=append_to_context)
    frame.interruptible = False
    return frame


def build_serializer(cfg: CallConfig, stream_id: str, call_id: str) -> Any:
    if cfg.audio_format == "web16k":
        return WebPCMSerializer()
    kwargs: dict[str, Any] = {
        "stream_id": stream_id,
        "call_id": call_id,
        "auth_id": env("PLIVO_AUTH_ID"),
        "auth_token": env("PLIVO_AUTH_TOKEN"),
        "params": PlivoFrameSerializer.InputParams(
            audio_in_sample_rate=cfg.sample_rate,
            audio_out_sample_rate=cfg.sample_rate,
        ),
    }
    if cfg.audio_format == "l16_16k":
        return PlivoL16FrameSerializer(big_endian=L16_BIG_ENDIAN, **kwargs)
    return PlivoFrameSerializer(**kwargs)


def turn_strategies(cfg: CallConfig) -> UserTurnStrategies | None:
    """smart = Pipecat default (LocalSmartTurnAnalyzerV3); timeout = fixed pause."""
    if cfg.turn == "smart":
        return None
    return UserTurnStrategies(
        stop=[SpeechTimeoutUserTurnStopStrategy(user_speech_timeout=TURN_SPEECH_TIMEOUT_S)]
    )


async def run_call(websocket: WebSocket, cfg: CallConfig, stream_id: str, call_id: str) -> None:
    pack = PACKS[cfg.language]
    log = logger.bind(call_id=call_id, combo=cfg.label)
    log.info("starting pipeline")

    transport = FastAPIWebsocketTransport(
        websocket=websocket,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            add_wav_header=False,
            serializer=build_serializer(cfg, stream_id, call_id),
        ),
    )

    stt = build_stt(cfg)
    tts = build_tts(cfg)
    llm = build_llm(cfg, instruction_for(cfg))

    end_call_schema = realestate.END_CALL if cfg.agent == "realestate" else END_CALL
    context = LLMContext(tools=ToolsSchema(standard_tools=[end_call_schema]))
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=VAD_STOP_SECS)),
            user_idle_timeout=SILENCE_TIMEOUT_S,
            user_turn_strategies=turn_strategies(cfg),
        ),
    )

    # Stereo call recording: left = caller, right = agent. Flushed when the call ends.
    recorder = AudioBufferProcessor(num_channels=2, auto_start_recording=True)

    @recorder.event_handler("on_audio_data")
    async def on_audio_data(_rec: Any, audio: bytes, sample_rate: int, channels: int) -> None:
        path = await asyncio.to_thread(_save_recording, call_id, audio, sample_rate, channels)
        log.info(f"recording saved {path} ({len(audio) / (2 * channels * sample_rate):.1f}s)")

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            user_aggregator,
            llm,
            tts,
            transport.output(),
            recorder,
            assistant_aggregator,
        ]
    )

    latency = UserBotLatencyObserver()
    csv_writer = TurnCsvWriter(cfg, call_id)

    is_web = cfg.audio_format == "web16k"

    async def to_browser(message: dict[str, Any]) -> None:
        """Send a JSON event to the browser call page (no-op on Plivo calls)."""
        if is_web:
            await worker.queue_frames([OutputTransportMessageUrgentFrame(message=message)])

    @latency.event_handler("on_latency_breakdown")
    async def on_latency_breakdown(_observer: Any, breakdown: Any) -> None:
        csv_writer.record(breakdown)
        total = getattr(breakdown, "total_secs", None)
        if total is not None:
            await to_browser({"type": "latency", "ms": round(float(total) * 1000)})

    @user_aggregator.event_handler("on_user_turn_stopped")
    async def on_user_turn_stopped(_agg: Any, _strategy: Any, message: Any) -> None:
        if getattr(message, "content", None):
            await to_browser({"type": "user", "text": message.content})

    @assistant_aggregator.event_handler("on_assistant_turn_stopped")
    async def on_assistant_turn_stopped(_agg: Any, message: Any) -> None:
        if getattr(message, "content", None):
            await to_browser(
                {
                    "type": "agent",
                    "text": message.content,
                    "interrupted": bool(getattr(message, "interrupted", False)),
                }
            )

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(
            audio_in_sample_rate=cfg.sample_rate,
            audio_out_sample_rate=cfg.sample_rate,
            enable_metrics=True,
            enable_usage_metrics=True,
        ),
        observers=[latency],
        idle_timeout_secs=MAX_CALL_S + 60,
    )
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)

    ending = False

    async def say_and_end(text: str) -> None:
        nonlocal ending
        if ending:
            return
        ending = True
        await worker.queue_frames([fixed_speech(text), EndFrame()])

    async def end_call(params: FunctionCallParams) -> None:
        args = dict(params.arguments)
        reason = args.get("reason") or args.get("outcome", "other")
        log.info(f"LLM requested end_call reason={reason}")
        if cfg.agent == "realestate":
            lead = _save_lead(cfg, call_id, args)
            await to_browser({"type": "lead", **lead})
        await params.result_callback({"status": "ending"})
        # Upstream EndTaskFrame lets queued speech (the goodbye) finish, then ends the call;
        # the serializer's auto_hang_up then hangs up via the Plivo REST API.
        await params.llm.push_frame(EndTaskFrame(), FrameDirection.UPSTREAM)

    llm.register_function("end_call", end_call)

    idle_count = 0

    @user_aggregator.event_handler("on_user_turn_idle")
    async def on_user_turn_idle(*_args: Any) -> None:
        nonlocal idle_count
        idle_count += 1
        if idle_count == 1:
            log.info("silence: re-prompt")
            await worker.queue_frames([TTSSpeakFrame(text=pack.reprompt)])
        else:
            log.info("silence: ending call")
            await say_and_end(pack.goodbye_silence)

    @user_aggregator.event_handler("on_user_turn_started")
    async def on_user_turn_started(*_args: Any) -> None:
        nonlocal idle_count
        idle_count = 0

    async def max_duration_guard() -> None:
        await asyncio.sleep(MAX_CALL_S)
        log.info("max duration reached")
        await say_and_end(pack.wrap_up)

    guard: asyncio.Task[None] | None = None

    @transport.event_handler("on_client_connected")
    async def on_client_connected(*_args: Any) -> None:
        nonlocal guard
        # Fixed disclosure first (not LLM-generated, not interruptible), kept in context.
        await worker.queue_frames([fixed_speech(opening_for(cfg))])
        guard = asyncio.create_task(max_duration_guard())

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(*_args: Any) -> None:
        log.info("Plivo stream disconnected")
        await runner.cancel()

    started = time.time()
    try:
        await runner.run()
    finally:
        if guard:
            guard.cancel()
        _save_transcript(cfg, call_id, context, time.time() - started)
        log.info("pipeline finished")


def recording_path(call_id: str) -> Path:
    return Path(RESULTS_DIR) / "audio" / "calls" / f"{call_id}.wav"


def _save_recording(call_id: str, audio: bytes, sample_rate: int, channels: int) -> Path:
    """Call audio, stored only under results/ (git-ignored)."""
    path = recording_path(call_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(audio)
    return path


def _save_lead(cfg: CallConfig, call_id: str, captured: dict[str, Any]) -> dict[str, Any]:
    """What the agent learned, appended to results/leads.jsonl (git-ignored)."""
    record = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "call_id": call_id,
        "language": cfg.language,
        "form": cfg.lead_details,
        "captured": {k: str(v)[:200] for k, v in captured.items() if v},
    }
    path = Path(RESULTS_DIR) / "leads.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def _save_transcript(cfg: CallConfig, call_id: str, context: LLMContext, secs: float) -> None:
    """Conversation text for quality review. Stored only under results/ (git-ignored)."""
    path = Path(RESULTS_DIR) / "transcripts" / f"{call_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        messages = context.get_messages()
    except Exception:  # noqa: BLE001 - spike: never fail the call on transcript save
        messages = []
    path.write_text(
        json.dumps(
            {
                "call_id": call_id,
                "combo": cfg.label,
                "duration_s": round(secs, 1),
                "messages": messages,
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )
