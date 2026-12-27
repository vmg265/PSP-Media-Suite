import functools
import http.server
import threading

import pytest

from core import downloader
from core.transcoder import probe


@pytest.fixture
def web(samples):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(samples)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.mark.parametrize("name, kind", [("ready.mp3", "audio"), ("square60.mkv", "video")])
def test_download_through_yt_dlp(web, tmp_path, name, kind):
    seen = []
    path, info = downloader.download(f"{web}/{name}", str(tmp_path), kind, on_progress=seen.append)
    assert probe(path)["streams"]
    assert seen and seen[-1] == 1.0
    assert info["id"]


def test_entries_are_normalized():
    video = downloader.normalize_entry({"id": "abc", "title": "T", "channel": "C", "duration": 5, "thumbnails": [
        {"url": "small", "width": 168}, {"url": "right", "width": 336}, {"url": "huge", "width": 1280}]})
    assert (video["url"], video["artist"], video["thumb"], video["is_playlist"]) == \
        ("https://www.youtube.com/watch?v=abc", "C", "right", False)
    playlist = downloader.normalize_entry({"id": "PLxyz", "title": "P"})
    assert playlist["is_playlist"] and playlist["url"].endswith("playlist?list=PLxyz")


def test_errors_are_explained():
    assert "Settings" in downloader.friendly_error(RuntimeError("ERROR: Sign in to confirm you’re not a bot"))
    assert downloader.friendly_error(OSError(28, "No space left on device")) == "Not enough space on the PSP."
    assert downloader.friendly_error(RuntimeError("ERROR: odd\nmore")) == "odd"
