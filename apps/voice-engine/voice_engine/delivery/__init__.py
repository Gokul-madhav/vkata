"""Streaming speech delivery: LLM text -> voice -> phone line (docs/speech-delivery.md).

- aggregation.py: cuts streamed LLM text into pieces for the voice (sentence / phrase mode)
- audio_guard.py: last check on audio before the phone line (stale, invalid, too much)
- timing.py: per-stage reply timing with p50/p95/p99 per call
"""
