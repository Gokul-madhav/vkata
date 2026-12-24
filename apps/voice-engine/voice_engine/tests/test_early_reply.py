"""The reply starts during the end-of-turn wait, and is heard only if the caller really stopped."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from pipecat.frames.frames import (
    Frame,
    LLMContextFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TranscriptionFrame,
    UserStoppedSpeakingFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.services.llm_service import LLMService
from pipecat.services.settings import LLMSettings
from pipecat.turns.user_start import TranscriptionUserTurnStartStrategy
from pipecat.turns.user_stop import SpeechTimeoutUserTurnStopStrategy
from pipecat.turns.user_turn_strategies import UserTurnStrategies
from pipecat.workers.runner import WorkerRunner

from voice_engine.conversation.early_reply import EarlyReplyStopStrategy
from voice_engine.conversation.session import turn_stop_strategy
from voice_engine.settings import VoiceSettings

WAIT = 0.3


class EchoLLM(LLMService[Any]):
    """Answers "re: <last user words>" and remembers what it was asked."""

    def __init__(self) -> None:
        super().__init__(settings=LLMSettings(model="echo"))
        self.asked: list[tuple[str, float]] = []

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if not isinstance(frame, LLMContextFrame):
            await self.push_frame(frame, direction)
            return
        message: Any = frame.context.messages[-1]
        self.asked.append((message["content"], asyncio.get_running_loop().time()))
        await self.push_frame(LLMFullResponseStartFrame())
        await self.push_frame(LLMTextFrame("re: " + message["content"]))
        await self.push_frame(LLMFullResponseEndFrame())


class Heard(FrameProcessor):
    def __init__(self) -> None:
        super().__init__()
        self.replies: list[tuple[str, float]] = []
        self.stopped_at: list[float] = []

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        now = asyncio.get_running_loop().time()
        if isinstance(frame, LLMTextFrame):
            self.replies.append((frame.text, now))
        elif isinstance(frame, UserStoppedSpeakingFrame):
            self.stopped_at.append(now)
        await self.push_frame(frame, direction)


Send = Callable[..., Awaitable[None]]


async def talk(script: Callable[[Send], Awaitable[None]]) -> tuple[EchoLLM, Heard, LLMContext]:
    context, llm, heard = LLMContext(), EchoLLM(), Heard()
    user, assistant = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            user_turn_strategies=UserTurnStrategies(
                start=[TranscriptionUserTurnStartStrategy()],
                stop=[EarlyReplyStopStrategy(user_speech_timeout=WAIT)],
            )
        ),
    )
    worker = PipelineWorker(
        Pipeline([user, llm, heard, assistant]), params=PipelineParams(), enable_rtvi=False
    )
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    run = asyncio.create_task(runner.run())

    async def send(*frames: Frame) -> None:
        await worker.queue_frames(list(frames))
        await asyncio.sleep(0.05)

    await asyncio.sleep(0.1)
    await script(send)
    await asyncio.sleep(WAIT + 0.3)
    await worker.stop_when_done()  # type: ignore[no-untyped-call]
    await asyncio.wait_for(run, 5)
    return llm, heard, context


def said(text: str) -> TranscriptionFrame:
    return TranscriptionFrame(text, "u", "t", finalized=True)


async def test_the_llm_is_asked_during_the_wait_and_heard_after_it() -> None:
    async def script(send: Send) -> None:
        await send(VADUserStartedSpeakingFrame())
        await send(VADUserStoppedSpeakingFrame(stop_secs=0.2))
        await send(said("three BHK price"))

    llm, heard, context = await talk(script)
    assert [q for q, _ in llm.asked] == ["three BHK price"]  # once, with the words once
    assert [r for r, _ in heard.replies] == ["re: three BHK price"]
    assert llm.asked[0][1] < heard.stopped_at[0] - 0.1  # asked before the wait was over
    assert heard.replies[0][1] >= heard.stopped_at[0]  # never heard before it
    users = [m["content"] for m in context.messages if m["role"] == "user"]  # type: ignore[index]
    assert users == ["three BHK price"]


async def test_a_caller_who_goes_on_speaking_never_hears_the_early_reply() -> None:
    async def script(send: Send) -> None:
        await send(VADUserStartedSpeakingFrame())
        await send(VADUserStoppedSpeakingFrame(stop_secs=0.2))
        await send(said("my budget is"))
        await send(VADUserStartedSpeakingFrame())
        await asyncio.sleep(WAIT)
        await send(VADUserStoppedSpeakingFrame(stop_secs=0.2))
        await send(said("eighty lakhs"))

    llm, heard, context = await talk(script)
    assert [q for q, _ in llm.asked] == ["my budget is", "my budget is eighty lakhs"]
    assert [r for r, _ in heard.replies] == ["re: my budget is eighty lakhs"]
    users = [m["content"] for m in context.messages if m["role"] == "user"]  # type: ignore[index]
    assert users == ["my budget is eighty lakhs"]


async def test_late_words_replace_the_early_reply() -> None:
    async def script(send: Send) -> None:
        await send(VADUserStartedSpeakingFrame())
        await send(VADUserStoppedSpeakingFrame(stop_secs=0.2))
        await send(said("yes"))
        await send(said("tomorrow at three"))

    llm, heard, _ = await talk(script)
    assert [r for r, _ in heard.replies] == ["re: yes tomorrow at three"]
    assert llm.asked[-1][0] == "yes tomorrow at three"


def test_the_switch_brings_back_the_plain_wait() -> None:
    on = turn_stop_strategy(VoiceSettings(environment="test"))
    off = turn_stop_strategy(VoiceSettings(environment="test", early_reply_enabled=False))
    assert isinstance(on, EarlyReplyStopStrategy)
    assert type(off) is SpeechTimeoutUserTurnStopStrategy
