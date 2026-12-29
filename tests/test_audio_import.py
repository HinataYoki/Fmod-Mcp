"""Audio intake checks run without Studio or project assets."""

import wave

import pytest

from fmod_direct.error_codes import FmodMCPError
from fmod_direct.path_safety import _is_blocked, safe_path
from fmod_direct.tools.sound_tools import _check_import


def pcm(path, width, frames):
    with wave.open(str(path), "wb") as target:
        target.setparams((1, width, 8000, 0, "NONE", "not compressed"))
        target.writeframes(frames)


@pytest.mark.parametrize("width", [1, 2, 3, 4])
def test_silence_check_allows_quiet_audio_after_a_long_lead_in(tmp_path, width):
    path = tmp_path / "音效.wav"
    silence = (b"\x80" if width == 1 else bytes(width)) * 150000
    pcm(path, width, silence)
    with pytest.raises(FmodMCPError, match="silence"):
        _check_import(str(path))
    # One low-level non-zero PCM sample after 18.75 seconds of digital silence.
    pcm(path, width, silence + b"\x01" + bytes(width - 1))
    assert _check_import(str(path)) == str(path.resolve())


def test_empty_audio_and_non_files_are_rejected(tmp_path):
    path = tmp_path / "empty.ogg"
    path.touch()
    with pytest.raises(FmodMCPError, match="Empty"):
        _check_import(str(path))
    wav = tmp_path / "no-frames.wav"
    pcm(wav, 2, b"")
    with pytest.raises(FmodMCPError, match="no samples"):
        _check_import(str(wav))
    with pytest.raises(FmodMCPError, match="not found"):
        _check_import(str(tmp_path))


def test_import_checks_whole_system_directory_names_and_input_paths(tmp_path):
    root = tmp_path.resolve()
    system = str(root / "System")
    assert _is_blocked(str(root / "System" / "test.wav"), system)
    assert not _is_blocked(str(root / "SystemMix" / "test.wav"), system)
    with pytest.raises(FmodMCPError, match="absolute"):
        safe_path("relative.wav")
    with pytest.raises(FmodMCPError, match="traversal"):
        safe_path(str(root / "sub" / ".." / "test.wav"))
