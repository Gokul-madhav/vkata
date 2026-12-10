"""Background sound (office, café, ...) mixed quietly under the agent's voice.

The agent's config picks the sound (`ambient_sound`, "none" = off) and its loudness
(`ambient_volume`). Sound files live in apps/voice-engine/assets/ambient/<name>.wav (or
.mp3/.ogg/.flac). Any sample rate and channel count: the file is turned into mono at the
call's rate when the call starts. Pipecat's output transport keeps the sound playing
between the agent's sentences, so the line never goes dead-silent. A missing file only
logs a warning: the call goes on without background sound.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf  # type: ignore[import-untyped]
from pipecat.audio.mixers.soundfile_mixer import SoundfileMixer

log = logging.getLogger(__name__)

SOUNDS = ("office", "call_centre", "cafe", "quiet_room", "retail", "traffic", "nature")
EXTENSIONS = (".wav", ".mp3", ".ogg", ".flac")
DEFAULT_VOLUME = 0.3


def sounds_dir() -> Path:
    """assets/ambient next to the code: /app/assets in the container, the app dir locally."""
    here = Path("assets/ambient")
    return here if here.is_dir() else Path(__file__).resolve().parents[2] / "assets" / "ambient"


def find_sound(name: str, directory: Path | None = None) -> Path | None:
    if name not in SOUNDS:
        return None
    base = directory or sounds_dir()
    for ext in EXTENSIONS:
        path = base / f"{name}{ext}"
        if path.is_file():
            return path
    return None


def load_mono(path: Path, sample_rate: int) -> np.ndarray:
    """A sound file as 16-bit mono at `sample_rate`."""
    data, rate = sf.read(str(path), dtype="float32", always_2d=True)
    mono = data.mean(axis=1)
    if rate != sample_rate and len(mono) > 1:
        n = round(len(mono) * sample_rate / rate)
        mono = np.interp(np.linspace(0, len(mono) - 1, n), np.arange(len(mono)), mono)
    return np.asarray(np.clip(mono, -1.0, 1.0) * 32767, dtype=np.int16)


class AmbientMixer(SoundfileMixer):
    """Pipecat's looping file mixer, but any file format/rate is converted on load."""

    def _load_sound_file(self, sound_name: str, file_name: str) -> None:
        try:
            self._sounds[sound_name] = load_mono(Path(file_name), self._sample_rate)
        except Exception as e:  # a bad file must never break the call
            log.warning("ambient sound unusable", extra={"file": file_name, "error": str(e)})


def build_ambient_mixer(
    config: dict[str, Any], directory: Path | None = None
) -> AmbientMixer | None:
    """The mixer for an agent's background sound, or None (off, unknown or file missing)."""
    name = str(config.get("ambient_sound") or "none")
    if name == "none":
        return None
    path = find_sound(name, directory)
    if path is None:
        log.warning("ambient sound file missing", extra={"sound": name})
        return None
    try:
        volume = float(config.get("ambient_volume", DEFAULT_VOLUME))
    except (TypeError, ValueError):
        volume = DEFAULT_VOLUME
    return AmbientMixer(
        sound_files={name: str(path)},
        default_sound=name,
        volume=min(max(volume, 0.0), 1.0),
        loop=True,
    )
