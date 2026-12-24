"""Start the reply while still making sure the caller has finished.

The caller's turn ends only after a short silence (`turn_speech_timeout_s`), so they can pause
mid-sentence without being cut off. Normally the LLM is asked after that wait. This strategy asks
it as soon as the transcript arrives and lets the wait run at the same time, so the wait costs
(almost) nothing.

It is safe because the early reply is only a guess until the wait is over: Pipecat's speculation
gate holds it back, and it is thrown away if the caller goes on speaking or more words arrive.
It is never spoken, never written to the conversation, and its tool calls never run (Pipecat
withdraws it and the normal reply makes the call). The price is a few wasted LLM tokens when a
guess is withdrawn.
"""

from __future__ import annotations

from typing import Any

from pipecat.frames.frames import (
    Frame,
    TranscriptionFrame,
    UserTurnResponseCancelFrame,
    VADUserStartedSpeakingFrame,
)
from pipecat.turns.types import UserTurnSpeculation
from pipecat.turns.user_stop import SpeechTimeoutUserTurnStopStrategy


class EarlyReplyStopStrategy(SpeechTimeoutUserTurnStopStrategy):  # type: ignore[no-untyped-call]
    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._turn_open = False
        self._guessed = False  # an early reply is running (or ready) for what was heard so far

    async def handle_user_turn_started(self) -> None:
        self._turn_open, self._guessed = True, False
        await super().handle_user_turn_started()  # type: ignore[no-untyped-call]

    async def handle_user_turn_stopped(self) -> None:
        self._turn_open = False
        await super().handle_user_turn_stopped()  # type: ignore[no-untyped-call]
        # Ended by something else (an idle timeout): nobody confirmed the guess.
        await self._withdraw()

    async def process_frame(self, frame: Frame) -> None:
        if isinstance(frame, UserTurnResponseCancelFrame):
            self._guessed = False  # withdrawn elsewhere, e.g. it wanted to call a tool
        elif isinstance(frame, VADUserStartedSpeakingFrame):
            await self._withdraw()
        elif isinstance(frame, TranscriptionFrame) and frame.text.strip():
            await self._withdraw()  # it answered only the first part
        await super().process_frame(frame)
        if (
            isinstance(frame, TranscriptionFrame)
            and frame.text.strip()
            and self._turn_open  # False when these words already ended the turn
            and not self._vad_user_speaking
        ):
            self._guessed = True
            # Empty text: the aggregator already holds the words and adds them itself.
            await self.start_user_turn_speculation(UserTurnSpeculation(text=""))

    async def report_user_turn_stopped(
        self,
        *,
        enable_user_speaking_frames: bool | None = None,
        confirms_speculation: bool = False,
    ) -> None:
        confirmed, self._guessed = self._guessed, False
        await super().report_user_turn_stopped(
            enable_user_speaking_frames=enable_user_speaking_frames,
            confirms_speculation=confirms_speculation or confirmed,
        )

    async def _withdraw(self) -> None:
        if self._guessed:
            self._guessed = False
            await self.cancel_user_turn_speculation()  # type: ignore[no-untyped-call]
