"""Browser call serializer: raw 16 kHz 16-bit mono PCM both ways over one WebSocket.

Wire format (spike/web/index.html is the only client):
  browser -> server  binary = 20 ms PCM16 mic chunk
  server -> browser  binary = PCM16 agent audio
                     text   = JSON event: {"type": "clear"} on barge-in, or any dict the
                              bot sends with OutputTransportMessageUrgentFrame (transcript,
                              latency, status)
"""

from __future__ import annotations

import json

from pipecat.frames.frames import (
    AudioRawFrame,
    Frame,
    InputAudioRawFrame,
    InterruptionFrame,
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
        if isinstance(frame, AudioRawFrame) and not isinstance(frame, InputAudioRawFrame):
            data = await self._resample_audio_out(frame)
            return data or None
        if isinstance(frame, (OutputTransportMessageFrame, OutputTransportMessageUrgentFrame)):
            return json.dumps(frame.message, ensure_ascii=False)
        return None

    async def deserialize(self, data: str | bytes) -> Frame | None:
        if isinstance(data, str) or not data:
            return None
        audio = await self._resample_audio_in(bytes(data))
        if not audio:
            return None
        return InputAudioRawFrame(audio=audio, sample_rate=self._sample_rate, num_channels=1)
