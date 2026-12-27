import os
import re
import time
import urllib.parse
import urllib.request

import pytest

from core import downloader
from core.web_server import PSPWebServer


@pytest.fixture
def site(settings, samples, monkeypatch):
    entry = {"url": "https://www.youtube.com/watch?v=1", "title": 'A <b>"song"</b> é', "artist": "X & Y", "duration": 61,
             "thumb": "", "is_playlist": False, "count": 0}
    monkeypatch.setattr(downloader, "search", lambda q, b=None, limit=10: {"playlist": None, "entries": [entry], "more": False})

    def download(url, folder, kind, browser=None, on_progress=None):
        path = os.path.join(folder, "source.flac")
        with open(path, "wb") as f:
            f.write((samples / "song.flac").read_bytes())
        return path, {}
    monkeypatch.setattr(downloader, "download", download)
    settings.server_port = 0
    server = PSPWebServer(settings)
    server.start()
    yield f"http://127.0.0.1:{server.port}"
    server.stop()


def test_search_download_and_save(site):
    page = urllib.request.urlopen(f"{site}/search?q=song").read().decode()
    assert "<b>\"song\"" not in page and "&lt;b&gt;" in page
    link = re.search(r'href="(/dl\?type=audio[^"]+)"', page).group(1).replace("&amp;", "&")
    status = urllib.request.urlopen(site + link)
    task = urllib.parse.urlparse(status.url).query
    for _ in range(100):
        page = urllib.request.urlopen(f"{site}/status?{task}").read().decode()
        if "Ready" in page:
            break
        time.sleep(0.1)
    with urllib.request.urlopen(f"{site}/serve_file?{task}") as r:
        assert r.headers["Content-Disposition"].endswith('.mp3"')
        assert r.read(3) == b"ID3"


def test_only_youtube_links_are_fetched(site):
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(f"{site}/dl?type=audio&url=http%3A%2F%2F192.168.1.1%2F")
    assert e.value.code == 404


def test_port_in_use_is_an_error(site, settings):
    settings.server_port = int(site.rsplit(":", 1)[1])
    with pytest.raises(OSError):
        PSPWebServer(settings).start()
