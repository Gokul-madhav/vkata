"""Background sound under the agent's voice."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf  # type: ignore[import-untyped]

from voice_engine.conversation.ambient import (
    AmbientMixer,
    build_ambient_mixer,
    find_sound,
    load_mono,
    sounds_dir,
)


def write(path: Path, rate: int, channels: int = 1, seconds: float = 1.0) -> Path:
    n = int(rate * seconds)
    tone = 0.5 * np.sin(np.linspace(0, 2 * np.pi * 220 * seconds, n))
    sf.write(str(path), np.repeat(tone[:, None], channels, axis=1), rate)
    return path


def test_off_unknown_and_missing_sounds_give_no_mixer(tmp_path: Path) -> None:
    assert build_ambient_mixer({}) is None
    assert build_ambient_mixer({"ambient_sound": "none"}) is None
    assert build_ambient_mixer({"ambient_sound": "jungle"}, tmp_path) is None
    assert build_ambient_mixer({"ambient_sound": "office"}, tmp_path) is None  # no file


def test_a_chosen_sound_builds_a_looping_mixer_with_its_volume(tmp_path: Path) -> None:
    write(tmp_path / "cafe.wav", 16000)
    mixer = build_ambient_mixer({"ambient_sound": "cafe", "ambient_volume": 0.2}, tmp_path)
    assert isinstance(mixer, AmbientMixer)
    assert mixer._volume == pytest.approx(0.2) and mixer._loop
    assert find_sound("cafe", tmp_path) == tmp_path / "cafe.wav"


def test_any_rate_and_stereo_file_becomes_mono_at_the_call_rate(tmp_path: Path) -> None:
    audio = load_mono(write(tmp_path / "x.wav", 44100, channels=2), 8000)
    assert audio.dtype == np.int16 and len(audio) == 8000  # 1 s at 8 kHz
    assert 10000 < int(np.abs(audio).max()) <= 32767


async def test_the_mixer_mixes_the_sound_into_silence(tmp_path: Path) -> None:
    write(tmp_path / "office.wav", 16000)
    mixer = build_ambient_mixer({"ambient_sound": "office"}, tmp_path)
    assert mixer is not None
    await mixer.start(8000)
    silence = b"\x00" * 320  # 20 ms at 8 kHz, 16-bit
    mixed = np.frombuffer(await mixer.mix(silence), dtype=np.int16)
    assert np.abs(mixed).max() > 0  # the line is never dead-silent
    await mixer.stop()  # type: ignore[no-untyped-call]


def test_the_shipped_quiet_room_sound_is_found() -> None:
    assert find_sound("quiet_room", sounds_dir()) is not None
