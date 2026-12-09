"""Plivo serializer variant for 16 kHz linear PCM (audio/x-l16;rate=16000).

Pipecat 1.17's PlivoFrameSerializer hard-codes mu-law for both directions
(pipecat/serializers/plivo.py: g711 encode/decode, contentType "audio/x-mulaw").
This subclass swaps the codec to raw 16-bit PCM so the L16 vs mu-law comparison
can be run. Byte order of Plivo's L16 payload is UNVERIFIED (RFC 3551 L16 is
big-endian; Plivo docs do not say), so it is configurable via L16_BIG_ENDIAN.
If the caller hears static or the STT returns garbage, flip that flag.
"""

from __future__ import annotations

import base64
import json
import sys

from pipecat.frames.frames import AudioRawFrame, Frame, InputAudioRawFrame
from pipecat.serializers.plivo import PlivoFrameSerializer


def _swap16(data: bytes) -> bytes:
    swapped = bytearray(len(data) - len(data) % 2)
    swapped[0::2] = data[1::2][: len(swapped) // 2]
    swapped[1::2] = data[0::2][: len(swapped) // 2]
    return bytes(swapped)


class PlivoL16FrameSerializer(PlivoFrameSerializer):
    def __init__(self, *args: object, big_endian: bool = False, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        # Pipecat PCM is native little-endian on x86/arm; swap only if wire is big-endian.
        self._swap = big_endian and sys.byteorder == "little"

    async def serialize(self, frame: Frame) -> str | bytes | None:
        if isinstance(frame, AudioRawFrame) and not isinstance(frame, InputAudioRawFrame):
            data = await self._resample_audio_out(frame)
            if not data:
                return None
            pcm = _swap16(data) if self._swap else data
            return json.dumps(
                {
                    "event": "playAudio",
                    "media": {
                        "contentType": "audio/x-l16",
                        "sampleRate": self._params.audio_out_sample_rate,
                        "payload": base64.b64encode(pcm).decode("utf-8"),
                    },
                    "streamId": self._stream_id,
                }
            )
        return await super().serialize(frame)

    async def deserialize(self, data: str | bytes) -> Frame | None:
        try:
            message = json.loads(data)
        except json.JSONDecodeError:
            return None
        if message.get("event") == "media":
            payload_b64 = message.get("media", {}).get("payload")
            if not payload_b64:
                return None
            pcm = base64.b64decode(payload_b64)
            if self._swap:
                pcm = _swap16(pcm)
            audio = await self._resample_audio_in(pcm)
            if not audio:
                return None
            return InputAudioRawFrame(audio=audio, num_channels=1, sample_rate=self._sample_rate)
        return await super().deserialize(data)
