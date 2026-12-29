"""Tell the LLM, next to each caller message, which language to answer in.

The language is decided in code (`shared_schemas/reply_language.py`), also with the language the
speech recognition heard. The line "(Reply in English. ...)" also has a few words on style and the
question the agent just asked, so it is not asked twice. It is added only to what is sent to the
LLM: never to the transcript or the stored conversation. No model or network call is made.

The prompt cache keeps working: the system prompt is not touched, and a message always gets the
same line, so everything the LLM has read before is sent again unchanged.
"""

from __future__ import annotations

from typing import Any

from pipecat.frames.frames import Frame, TranscriptionFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from shared_schemas.reply_language import is_caller_text, reply_language, reply_note

SUMMARY = "Conversation summary:"  # Pipecat's message in place of the oldest part of a long call


def _is_the_call(first: Any) -> bool:
    text = first.get("content") if isinstance(first, dict) else None
    return isinstance(text, str) and (text.startswith(SUMMARY) or not is_caller_text(text))


class ReplyLanguageGuide(FrameProcessor):
    """Sits right after the speech recognition; `attach` connects it to the LLM."""

    def __init__(self, languages: tuple[str, ...], initial: str) -> None:
        super().__init__()
        self._languages = languages
        self._start = initial
        self._summary = ""
        self._heard: dict[str, str] = {}  # what was said -> the language it was heard in
        self.current = initial

    def attach(self, llm: Any) -> None:
        for service in getattr(llm, "llms", None) or [llm]:
            adapter = service.get_llm_adapter()
            read = adapter.get_messages

            def messages(context: Any, *, _read: Any = read, **kwargs: Any) -> list[Any]:
                return self.annotate(_read(context, **kwargs))

            adapter.get_messages = messages

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame) and frame.language and frame.text.strip():
            self._heard.setdefault(frame.text.strip(), str(frame.language))
        await self.push_frame(frame, direction)

    def _heard_in(self, text: str) -> str | None:
        # The longest match: a word heard later must not change the note of an older message.
        said = max((s for s in self._heard if s in text), key=len, default=None)
        return self._heard[said] if said else None

    def annotate(self, messages: list[Any]) -> list[Any]:
        """A copy of the messages with the reply language on every caller message."""
        if not messages or not _is_the_call(messages[0]):
            return messages  # another job for the same LLM, e.g. summing up a long call
        language = self._start
        agent_said = ""
        out: list[Any] = []
        for message in messages:
            text = message.get("content") if isinstance(message, dict) else None
            if not isinstance(text, str) or message.get("role") != "user":
                if isinstance(text, str) and message.get("role") == "assistant":
                    agent_said = text
                out.append(message)
                continue
            if text.startswith(SUMMARY):
                if text != self._summary:  # the start of the call is gone: go on from here
                    self._summary, self._start = text, self.current
                language = self._start
                out.append(message)
                continue
            if not is_caller_text(text):
                out.append(message)
                continue
            language = reply_language(text, self._languages, language, self._heard_in(text))
            out.append({**message, "content": f"{text}\n{reply_note(language, agent_said, text)}"})
        self.current = language
        return out
