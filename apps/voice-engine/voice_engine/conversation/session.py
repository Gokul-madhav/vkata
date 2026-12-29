"""One Pipecat pipeline per conversation (voice-engine.md section 3):

    transport.input -> STT -> user aggregator (Silero VAD, turn timeout, idle timeout)
      -> LLM (+ tools, failover) -> TTS -> transport.output -> assistant aggregator

The same builder serves a Plivo call (mu-law 8 kHz, side effects through the api) and a
browser test (PCM 16 kHz, dry-run tools, transcript sent back to the page).

Opening: the AI-identity and recording disclosures are fixed TTS (not LLM output, not
interruptible, the caller is muted until they finish), then the greeting. Ending: the caller
hangs up, the LLM calls end_call after its goodbye, or `CallControl` ends it (silence, max
duration, dead air, errors, shutdown). Closing the stream ends a Plivo call (keepCallAlive with
nothing after <Stream>).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from fastapi import WebSocket
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    EndFrame,
    EndWorkerFrame,
    Frame,
    FunctionCallResultProperties,
    InterruptionFrame,
    LLMFullResponseStartFrame,
    LLMMessagesAppendFrame,
    LLMRunFrame,
    LLMTextFrame,
    OutputTransportMessageUrgentFrame,
    TTSSpeakFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.observers.error_observer import ErrorObserver
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMAssistantAggregatorParams,
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameDirection
from pipecat.services.llm_service import FunctionCallParams
from pipecat.transports.websocket.fastapi import (
    FastAPIWebsocketParams,
    FastAPIWebsocketTransport,
)
from pipecat.turns.user_mute.mute_until_first_bot_complete_user_mute_strategy import (
    MuteUntilFirstBotCompleteUserMuteStrategy,
)
from pipecat.turns.user_start import (
    MinWordsUserTurnStartStrategy,
    TranscriptionUserTurnStartStrategy,
    VADUserTurnStartStrategy,
)
from pipecat.turns.user_stop.speech_timeout_user_turn_stop_strategy import (
    SpeechTimeoutUserTurnStopStrategy,
)
from pipecat.turns.user_turn_strategies import UserTurnStrategies
from pipecat.utils.context.llm_context_summarization import LLMAutoContextSummarizationConfig
from pipecat.workers.runner import WorkerRunner

from voice_engine.conversation import vendor_errors
from voice_engine.conversation.agent import AgentRuntime
from voice_engine.conversation.ambient import build_ambient_mixer
from voice_engine.conversation.control import CallControl, ControlLimits
from voice_engine.conversation.early_reply import EarlyReplyStopStrategy
from voice_engine.conversation.opt_out import asks_not_to_be_called
from voice_engine.conversation.phrases import phrases_for
from voice_engine.conversation.providers import (
    build_llm,
    build_stt,
    build_tts,
    fallback_choice,
    prewarm_llm,
    tts_language_update,
)
from voice_engine.conversation.reply_guide import ReplyLanguageGuide
from voice_engine.conversation.reporting import (
    CallReport,
    ReportSink,
    TurnLatencyObserver,
    Usage,
    UsageObserver,
)
from voice_engine.conversation.tools import (
    ToolBackend,
    booking_result,
    knowledge_result,
    last_caller_words,
    slots_result,
    tools_for,
    voice_system_prompt,
)
from voice_engine.conversation.vendor_errors import credits_exhausted
from voice_engine.conversation.voice_language import VoiceLanguageSwitcher
from voice_engine.delivery.audio_guard import AudioGuard
from voice_engine.delivery.line_monitor import LineMonitor
from voice_engine.delivery.timing import SpeechTimingObserver
from voice_engine.settings import VoiceSettings
from voice_engine.speech import build_preparer
from voice_engine.speech.observe import TTSActivityObserver

log = logging.getLogger(__name__)
CALL_CONNECTED = "(The call has connected.)"  # same first turn as the api's text console


@dataclass
class SessionIO:
    """Where a session's side effects go."""

    tools: ToolBackend
    sink: ReportSink
    on_event: Callable[..., Awaitable[None]]  # (kind, detail="")
    on_completed: Callable[[str, Usage, dict[str, str]], Awaitable[None]]
    browser: bool = False  # also send transcript/latency events over the socket


@dataclass
class SessionResult:
    end_reason: str
    usage: Usage
    turns_p50_ms: int | None
    turns_p95_ms: int | None
    tool_calls: list[str] = field(default_factory=list)


def turn_start_strategies(settings: VoiceSettings) -> list[Any] | None:
    """How the caller starts a turn, and so when they cut the agent off.

    - Barge-in off: the caller's speech still starts a turn but never interrupts the agent.
    - Barge-in on, ``barge_in_min_words`` > 1: while the agent speaks, the caller must say
      that many transcribed words to interrupt it, so a TV, a video or people nearby don't
      make it stop mid-sentence. When the agent is quiet, one word starts the caller's turn.
    - Barge-in on, 1 word: Pipecat's defaults (any detected voice interrupts).
    """
    if not settings.tts_barge_in_enabled:
        return [
            VADUserTurnStartStrategy(enable_interruptions=False),
            TranscriptionUserTurnStartStrategy(enable_interruptions=False),
        ]
    if settings.barge_in_min_words > 1:
        return [MinWordsUserTurnStartStrategy(min_words=settings.barge_in_min_words)]
    return None


def turn_stop_strategy(settings: VoiceSettings) -> SpeechTimeoutUserTurnStopStrategy:
    kind = (
        EarlyReplyStopStrategy
        if settings.early_reply_enabled
        else SpeechTimeoutUserTurnStopStrategy
    )
    return kind(user_speech_timeout=settings.turn_speech_timeout_s)


def fixed_speech(text: str, *, append_to_context: bool = True, interruptible: bool = True) -> Frame:
    frame = TTSSpeakFrame(text=text, append_to_context=append_to_context)
    if not interruptible:
        frame.interruptible = False
    return frame


class _BotSpeechObserver(BaseObserver):
    """Bot speech start/stop (once per frame) for dead-air control and the disclosure event."""

    def __init__(
        self,
        on_started: Callable[[], Any],
        on_stopped: Callable[[], Awaitable[None]],
        on_reply_text: Callable[[], Any],
    ) -> None:
        super().__init__()
        self.reply_has_text = False  # the LLM's latest reply (one answer to one request)
        self._on_started = on_started
        self._on_stopped = on_stopped
        self._on_reply_text = on_reply_text
        self._seen: set[int] = set()

    async def on_push_frame(self, data: FramePushed) -> None:
        frame = data.frame
        if isinstance(frame, LLMTextFrame):
            if frame.text.strip():
                self.reply_has_text = True
            self._on_reply_text()  # idempotent per turn
            return
        if not isinstance(
            frame, LLMFullResponseStartFrame | BotStartedSpeakingFrame | BotStoppedSpeakingFrame
        ):
            return
        if frame.id in self._seen:
            return
        self._seen.add(frame.id)
        if frame.broadcast_sibling_id is not None:
            # The transport sends one copy each way: count it once, or the holding line would
            # pass for the real reply and a call that never gets one would not end.
            self._seen.add(frame.broadcast_sibling_id)
        if isinstance(frame, LLMFullResponseStartFrame):
            self.reply_has_text = False
        elif isinstance(frame, BotStartedSpeakingFrame):
            self._on_started()
        else:
            await self._on_stopped()


async def run_session(  # noqa: PLR0915  (one pipeline, wired in one place)
    websocket: WebSocket,
    *,
    agent: AgentRuntime,
    serializer: Any,
    sample_rate: int,
    settings: VoiceSettings,
    io: SessionIO,
    speak_disclosures: bool,
    force_end: asyncio.Event,
) -> SessionResult:
    phrases = phrases_for(agent.language)
    report = CallReport()
    tool_calls: list[str] = []

    transport = FastAPIWebsocketTransport(
        websocket=websocket,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            add_wav_header=False,
            serializer=serializer,
            # Background sound (office, café, ...) under the agent's voice; None = off.
            audio_out_mixer=build_ambient_mixer(agent.raw),
        ),
    )
    stt = build_stt(agent, settings, sample_rate)
    # Speech preparation (voice_engine/speech): LLM text -> TTS-ready text, TTS side only.
    preparer = build_preparer(settings, agent.language)
    # Streaming delivery (voice_engine/delivery): last audio check before the line, and timing.
    audio_guard = AudioGuard(
        max_reply_s=settings.tts_audio_buffer_limit,
        sentence_pause_ms=settings.tts_sentence_pause_ms,
        trim_start=settings.tts_trim_start_silence,
    )
    line = LineMonitor(freeze_s=settings.line_freeze_s)
    speech_timing = SpeechTimingObserver(audio_guard=audio_guard)
    tts = build_tts(
        agent,
        settings,
        sample_rate,
        text_transforms=[("*", preparer.tts_transform)] if preparer else None,
        on_phrase=speech_timing.phrase_ready,
    )
    llm = build_llm(
        agent,
        settings,
        voice_system_prompt(
            agent.system_prompt,
            agent.handoff_enabled,
            human_like=settings.human_like_responses_enabled,
        ),
    )
    has_fallback = fallback_choice(agent, settings) is not None

    context = LLMContext(
        messages=[{"role": "user", "content": CALL_CONNECTED}],
        tools=tools_for(agent.handoff_enabled),
    )
    user_agg, assistant_agg = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(
                params=VADParams(
                    stop_secs=settings.vad_stop_secs,
                    start_secs=settings.vad_start_secs,
                    confidence=settings.vad_confidence,
                    min_volume=settings.vad_min_volume,
                )
            ),
            user_idle_timeout=float(agent.silence_timeout_s),
            user_turn_strategies=UserTurnStrategies(
                start=turn_start_strategies(settings),
                stop=[turn_stop_strategy(settings)],
            ),
            # The disclosures can't be talked over (and an early "hello" isn't a turn).
            user_mute_strategies=[MuteUntilFirstBotCompleteUserMuteStrategy()],
        ),
        assistant_params=LLMAssistantAggregatorParams(
            enable_auto_context_summarization=True,
            auto_context_summarization_config=LLMAutoContextSummarizationConfig(
                max_context_tokens=settings.context_summary_tokens,
                max_unsummarized_messages=24,
            ),
        ),
    )
    # Multilingual agents: each reply is spoken by its own language's voice (voice_language.py).
    speech_steps: list[Any] = [tts]
    hearing_steps: list[Any] = [stt]
    # Which language to answer in is decided here, not left to the LLM (reply_guide.py). The same
    # note keeps the style right during a long call, also for agents with one language.
    guide = ReplyLanguageGuide(agent.languages, agent.language)
    guide.attach(llm)
    hearing_steps.append(guide)
    if len(agent.languages) > 1:

        def language_changed(language: str) -> None:
            control.phrases = phrases_for(language)
            if preparer is not None:
                preparer.language = language

        speech_steps.insert(
            0,
            VoiceLanguageSwitcher(
                languages=agent.languages,
                initial=agent.language,
                make_update=lambda language: tts_language_update(agent, language),
                on_change=language_changed,
                wanted=lambda: guide.current,
            ),
        )
    pipeline = Pipeline(
        [
            transport.input(),
            line,
            *hearing_steps,
            user_agg,
            llm,
            *speech_steps,
            audio_guard,
            transport.output(),
            assistant_agg,
        ]
    )

    worker: PipelineWorker | None = None

    async def queue(*frames: Frame) -> None:
        if worker is not None:
            await worker.queue_frames(list(frames))

    async def to_browser(message: dict[str, Any]) -> None:
        if io.browser:
            await queue(OutputTransportMessageUrgentFrame(message=message))

    class Actions:
        async def say(self, text: str) -> None:
            # Straight to the voice: from the start of the pipeline it would wait behind an LLM
            # that hangs, which is just when "one moment" is needed.
            await speech_steps[0].queue_frame(fixed_speech(text))

        async def say_and_end(self, text: str, reason: str) -> None:
            frames: list[Frame] = [fixed_speech(text, interruptible=False)] if text else []
            await to_browser({"type": "ending", "reason": reason})
            if control.reply_missing:
                frames.insert(0, InterruptionFrame())  # let go of an LLM that hangs
            await queue(*frames, EndFrame())

        async def nudge(self, note: str) -> None:
            await queue(
                LLMMessagesAppendFrame(messages=[{"role": "user", "content": note}], run_llm=False)
            )

    control = CallControl(
        phrases,
        ControlLimits(
            silence_reprompts=agent.silence_reprompts,
            max_duration_s=float(agent.max_call_duration_s),
            wrap_up_warning_s=float(settings.wrap_up_warning_s),
            dead_air_s=settings.dead_air_s,
        ),
        Actions(),
    )
    opted_out = False

    # ---------- tools ----------

    async def with_timeout(coro: Awaitable[Any]) -> Any:
        return await asyncio.wait_for(coro, timeout=settings.tool_timeout_s)

    async def retrieve_knowledge(params: FunctionCallParams) -> None:
        tool_calls.append("retrieve_knowledge")
        query = str(params.arguments.get("query") or "")[:500]
        try:
            said = last_caller_words(context.get_messages())
            items = await with_timeout(io.tools.retrieve(query, said)) if query else []
        except (TimeoutError, Exception):
            log.warning("retrieve_knowledge failed or timed out")
            items = []
        await to_browser({"type": "tool", "name": "retrieve_knowledge", "found": len(items)})
        await params.result_callback(knowledge_result(items))

    async def send_information(params: FunctionCallParams) -> None:
        tool_calls.append("send_information")
        details = str(params.arguments.get("details") or "")[:2000]
        try:
            await with_timeout(io.tools.send_information(details))
            result = {"ok": True, "note": "Saved. A person from the team will follow up."}
        except Exception:
            log.warning("follow-up tool failed", extra={"tool": "send_information"})
            result = {"ok": False, "note": "Could not save it. Say the team will follow up."}
        await to_browser({"type": "tool", "name": "send_information", "ok": result["ok"]})
        await params.result_callback(result)

    async def check_slots(params: FunctionCallParams) -> None:
        tool_calls.append("check_slots")
        try:
            day = str(params.arguments.get("date") or "")[:20]
            result = slots_result(await with_timeout(io.tools.check_slots(day)))
        except Exception:
            log.warning("check_slots failed or timed out")
            result = {
                "can_book": False,
                "note": "The calendar can't be reached right now. Don't offer times: ask what "
                "suits them and say a person will call to confirm.",
            }
        await to_browser({"type": "tool", "name": "check_slots", "ok": result["can_book"]})
        await params.result_callback(result)

    async def book_slot(params: FunctionCallParams) -> None:
        tool_calls.append("book_slot")
        args = params.arguments
        try:
            data = await with_timeout(
                io.tools.book_slot(
                    str(args.get("date") or "")[:20],
                    str(args.get("time") or "")[:10],
                    str(args.get("name") or "")[:120],
                    str(args.get("details") or "")[:2000],
                )
            )
            result = booking_result(data)
        except Exception:
            log.warning("book_slot failed or timed out")
            result = {
                "booked": False,
                "note": "It is not sure the booking was saved. Say a person from the team will "
                "call to confirm the time; don't say it is booked.",
            }
        await to_browser({"type": "tool", "name": "book_slot", "ok": result["booked"]})
        await params.result_callback(result)

    async def save_opt_out() -> bool:
        nonlocal opted_out
        opted_out = True
        ok = False
        for _attempt in range(2):  # compliance-critical: one retry
            try:
                await with_timeout(io.tools.record_opt_out())
                ok = True
                break
            except Exception:
                log.error("record_opt_out failed")
        await to_browser({"type": "tool", "name": "record_opt_out", "ok": ok})
        return ok

    async def record_opt_out(params: FunctionCallParams) -> None:
        tool_calls.append("record_opt_out")
        ok = await save_opt_out()
        # Never claim it was saved when it wasn't. The end reason `opt_out` still reaches the
        # api at the end of the call, which records the opt-out there as a backstop.
        note = (
            "The number will not be called again. Confirm briefly, say goodbye, then use end_call."
            if ok
            else "Saving the request is delayed; the team will make sure you are not called "
            "again. Say that briefly, say goodbye, then use end_call."
        )
        await params.result_callback({"ok": ok, "note": note})

    async def transfer_to_human(params: FunctionCallParams) -> None:
        tool_calls.append("transfer_to_human")
        reason = str(params.arguments.get("reason") or "")[:500]
        try:
            res = await with_timeout(io.tools.transfer(reason))
        except Exception:
            log.warning("transfer failed")
            await params.result_callback(
                {"transferred": False, "note": "Transfer failed. Say a person will call back."}
            )
            return
        await to_browser({"type": "tool", "name": "transfer_to_human", "ok": res.transferred})
        if not res.transferred:
            await params.result_callback({"transferred": False, "note": res.message})
            return
        control.mark_ending("transferred")
        await to_browser({"type": "ending", "reason": "transferred"})
        await params.result_callback(
            {"transferred": True, "note": "Say nothing more."},
            properties=FunctionCallResultProperties(run_llm=False),
        )
        await queue(fixed_speech(control.phrases.transferring, interruptible=False), EndFrame())

    async def end_call(params: FunctionCallParams) -> None:
        tool_calls.append("end_call")
        reason = "opt_out" if opted_out else str(params.arguments.get("reason") or "completed")
        control.mark_ending(reason)
        await to_browser({"type": "ending", "reason": reason})
        # The goodbye came with this call: asking the LLM again would say a second one. Without
        # any words it is asked once more, so the caller is not cut off in silence.
        await params.result_callback(
            {"status": "ending"},
            properties=FunctionCallResultProperties(run_llm=not speech.reply_has_text),
        )
        # Upstream end: queued speech (the goodbye) finishes first, then the pipeline stops.
        await params.llm.push_frame(EndWorkerFrame(), FrameDirection.UPSTREAM)

    llm.register_function("retrieve_knowledge", retrieve_knowledge)
    llm.register_function("send_information", send_information)
    llm.register_function("check_slots", check_slots)
    llm.register_function("book_slot", book_slot)
    llm.register_function("record_opt_out", record_opt_out)
    llm.register_function("end_call", end_call)
    if agent.handoff_enabled:
        llm.register_function("transfer_to_human", transfer_to_human)

    # ---------- observers ----------

    latency = TurnLatencyObserver()
    usage_observer = UsageObserver(report)
    errors = ErrorObserver()
    tts_activity = TTSActivityObserver()
    disclosure_reported = False
    llm_failovers = 0

    async def on_bot_stopped() -> None:
        nonlocal disclosure_reported
        if not disclosure_reported and speak_disclosures and agent.disclosures:
            disclosure_reported = True
            try:
                await io.on_event("disclosures_spoken")
            except Exception:
                log.warning("could not report disclosures_spoken")

    speech = _BotSpeechObserver(control.on_bot_started, on_bot_stopped, control.on_reply_text)

    @latency.event_handler("on_latency_breakdown")
    async def on_latency(_obs: Any, breakdown: Any) -> None:
        greeting = str(getattr(breakdown, "measured_from", "") or "").endswith("connected")
        if greeting and report.turns:
            return  # after an interruption it is timed from the call's start: not a reply time
        turn = report.add_turn(breakdown, greeting=greeting)
        log.info("reply time", extra=asdict(turn))
        await to_browser({"type": "latency", "turn": turn.turn_no, "ms": turn.total_ms})

    told: set[str] = set()  # account problems already sent to the api

    @errors.event_handler("on_error")
    async def on_error(_obs: Any, event: Any) -> None:
        nonlocal llm_failovers
        log.warning(
            "pipeline error",
            extra={"processor": event.processor, "usable": event.processor_usable},
        )
        processor = str(event.processor)
        account = vendor_errors.account_problem(processor, str(event.message))
        if account and account not in told:
            told.add(account)
            with contextlib.suppress(Exception):
                await io.on_event("vendor_problem", account)
        if credits_exhausted(str(event.message)) and re.search(r"tts|stt", processor.lower()):
            # The vendor's account is empty: the agent can't speak or listen until someone adds
            # credits, and retrying only repeats it. End now with a reason that says so.
            if control.mark_ending(vendor_errors.END_REASON):
                detail = vendor_errors.credits_detail(processor)
                log.error("vendor credits exhausted", extra={"processor": processor})
                with contextlib.suppress(Exception):
                    await io.on_event("error", detail)
                await to_browser({"type": "error", "text": detail})
                await queue(EndFrame())
            return
        if event.processor_usable:
            return
        if "llm" in str(event.processor).lower() and has_fallback and llm_failovers == 0:
            llm_failovers += 1  # the switcher moves to the fallback LLM
            return
        with contextlib.suppress(Exception):
            await io.on_event("error")
        if "tts" in str(event.processor).lower():
            # The voice itself is gone: no apology can be spoken. End now, no dead air.
            if control.mark_ending("technical"):
                await queue(EndFrame())
            return
        await control.on_fatal_error()

    # ---------- transcript and turn events ----------

    user_started_ms: int | None = None
    bot_started_ms: int | None = None

    @user_agg.event_handler("on_user_turn_started")
    async def on_user_started(*_args: Any) -> None:
        nonlocal user_started_ms
        user_started_ms = report.now_ms()
        control.on_user_started()

    @user_agg.event_handler("on_user_turn_stopped")
    async def on_user_stopped(_agg: Any, _strategy: Any, message: Any) -> None:
        text = str(getattr(message, "content", "") or "")
        report.add_segment("caller", text, start_ms=user_started_ms)
        control.on_user_stopped()
        if text:
            await to_browser({"type": "user", "text": text})
        if not opted_out and asks_not_to_be_called(text):
            # Saved at once, whatever the LLM does next (it may forget the tool, or the caller
            # may hang up). Saving it twice is harmless.
            log.info("the caller asked not to be called again")
            await save_opt_out()

    @user_agg.event_handler("on_user_turn_idle")
    async def on_user_idle(*_args: Any) -> None:
        await control.on_user_idle()

    @assistant_agg.event_handler("on_assistant_turn_started")
    async def on_bot_turn_started(*_args: Any) -> None:
        nonlocal bot_started_ms
        bot_started_ms = report.now_ms()

    @assistant_agg.event_handler("on_assistant_turn_stopped")
    async def on_bot_turn_stopped(_agg: Any, message: Any) -> None:
        text = str(getattr(message, "content", "") or "")
        interrupted = bool(getattr(message, "interrupted", False))
        report.add_segment("agent", text, start_ms=bot_started_ms, interrupted=interrupted)
        if text:
            await to_browser({"type": "agent", "text": text, "interrupted": interrupted})

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(
            audio_in_sample_rate=sample_rate,
            audio_out_sample_rate=sample_rate,
            enable_metrics=True,
            enable_usage_metrics=True,
        ),
        observers=[latency, usage_observer, errors, speech, tts_activity, speech_timing],
        enable_rtvi=False,  # our own small event set goes to the browser, nothing else
        idle_timeout_secs=agent.max_call_duration_s + 60,
    )
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)

    background: list[asyncio.Task[None]] = []

    @transport.event_handler("on_client_connected")
    async def on_connected(*_args: Any) -> None:
        frames: list[Frame] = []
        if speak_disclosures and agent.disclosures:
            frames.append(
                fixed_speech(agent.disclosures, append_to_context=False, interruptible=False)
            )
        if agent.greeting:
            frames.append(fixed_speech(agent.greeting))
            # The greeting is fixed text: use the time it plays to load Claude's prompt.
            background.append(asyncio.create_task(prewarm_llm(llm, context)))
        else:
            frames.append(LLMRunFrame())
        await queue(*frames)
        control.start()

    @transport.event_handler("on_client_disconnected")
    async def on_disconnected(*_args: Any) -> None:
        control.mark_ending("caller_hung_up")
        await runner.cancel()

    async def flush_loop() -> None:
        while True:
            await asyncio.sleep(settings.flush_interval_s)
            try:
                await report.flush(io.sink)
            except Exception:
                log.warning("transcript flush failed; will retry")

    async def watch_shutdown() -> None:
        await force_end.wait()
        await control.end("shutdown", control.phrases.shutdown_goodbye)

    background += [asyncio.create_task(flush_loop()), asyncio.create_task(watch_shutdown())]
    background.append(asyncio.create_task(line.watch_program()))
    try:
        await runner.run()
    finally:
        control.stop()
        for task in background:
            task.cancel()
        usage = report.finish()
        end_reason = control.end_reason or "caller_hung_up"
        if opted_out:
            # Also when the caller hung up first: the API saves the opt-out from this report if
            # the request during the call did not get through.
            end_reason = "opt_out"
        sources = {"stt": agent.stt.label, "llm": agent.llm.label, "tts": agent.tts.label}
        for attempt in range(2):
            try:
                await report.flush(io.sink)
                await io.on_completed(end_reason, usage, sources)
                break
            except Exception:
                log.warning("final report failed", extra={"attempt": attempt + 1})
        p50, p95 = report.p50_p95()
        log.info(
            "session finished",
            extra={
                "end_reason": end_reason,
                "turns": len(report.turns),
                "p50_ms": p50,
                "p95_ms": p95,
                "call_s": usage.call_seconds,
                "tts_generations": tts_activity.generations,
                **(preparer.stats.summary() if preparer else {}),
                **audio_guard.stats.summary(),
                **line.summary(),
                **speech_timing.summary(),
            },
        )
    return SessionResult(end_reason, usage, p50, p95, tool_calls)
