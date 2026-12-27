import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.config import Settings  # noqa: E402
from core.transcoder import get_ffmpeg_path  # noqa: E402


def ffmpeg(*args):
    subprocess.run([get_ffmpeg_path(), "-y", "-v", "error", *map(str, args)], check=True)


@pytest.fixture
def drive(tmp_path):
    root = tmp_path / "PSP_STICK"
    for folder in ("MUSIC", "VIDEO", "PICTURE", "PSP/PLAYLIST/MUSIC", "PSP/PLAYLIST/VIDEO", "PSP/SAVEDATA"):
        (root / folder).mkdir(parents=True)
    return root


@pytest.fixture
def settings():
    return Settings(parallel_jobs=2)


@pytest.fixture(scope="session")
def samples(tmp_path_factory):
    """Small real media files covering what people actually add."""
    d = tmp_path_factory.mktemp("samples")
    ffmpeg("-f", "lavfi", "-i", "sine=440:d=2", "-metadata", "title=Real Title", "-metadata", "artist=Real Artist",
           "-metadata", "album=Real Album", "-ar", "44100", "-b:a", "128k", "-id3v2_version", "3", d / "ready.mp3")
    ffmpeg("-f", "lavfi", "-i", "sine=440:d=2", "-metadata", "artist=Flac Artist", d / "song.flac")
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=640x480:r=60:d=2", "-f", "lavfi", "-i", "sine=300:d=2", "-shortest",
           "-pix_fmt", "yuv420p", d / "square60.mkv")
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=1200x1800", "-frames:v", "1", d / "tall.png")
    return d
