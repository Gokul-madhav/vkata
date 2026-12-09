"""Browser test serializer: raw 16 kHz 16-bit mono PCM both ways on one WebSocket (from the
Phase 0.5 spike). The web app's voice console is the only client.

  browser -> server  binary = PCM16 mic chunk (20 ms)
  server -> browser  binary = PCM16 agent audio
                     text   = JSON: {"type": "clear"} on barge-in, or a session event
                              (user / agent / latency / tool / ended)
"""

from __future__ import annotations

import json

from pipecat.frames.frames import (
    Frame,
    InputAudioRawFrame,
    InterruptionFrame,
    OutputAudioRawFrame,
    OutputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
)
from pipecat.serializers.base_serializer import FrameSerializer

WEB_SAMPLE_RATE = 16000


class WebPCMSerializer(FrameSerializer):
    def __init__(self) -> None:
        super().__init__(
            FrameSerializer.InputParams(
                audio_in_sample_rate=WEB_SAMPLE_RATE, audio_out_sample_rate=WEB_SAMPLE_RATE
            )
        )

    async def serialize(self, frame: Frame) -> str | bytes | None:
        if isinstance(frame, InterruptionFrame):
            return json.dumps({"type": "clear"})
        if isinstance(frame, OutputAudioRawFrame):
            data = await self._resample_audio_out(frame)
            return data or None
        if isinstance(frame, OutputTransportMessageFrame | OutputTransportMessageUrgentFrame):
            return json.dumps(frame.message, ensure_ascii=False)
        return None

    async def deserialize(self, data: str | bytes) -> Frame | None:
        if isinstance(data, str) or not data:
            return None
        audio = await self._resample_audio_in(bytes(data))
        if not audio:
            return None
        return InputAudioRawFrame(audio=audio, sample_rate=self._sample_rate, num_channels=1)
