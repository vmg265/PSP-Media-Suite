import os
import threading

import pytest

from core import transfer
from core.backup import make_plan
from core.demo import DemoPSP
from core.media_manager import resolve_playlist, scan_media
from core.transcoder import is_psp_ready_audio, is_psp_ready_video, probe
from core.transfer import FAILED, TransferEngine, item_from_file


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    return DemoPSP(str(tmp_path_factory.mktemp("demo")))


def test_go_has_two_filled_storages_and_can_be_unplugged(demo):
    demo.connect("go")
    internal, card = demo.devices()
    assert (internal.tag, card.tag) == ("Internal", "Memory Stick") and internal.demo
    assert 0 < internal.free < internal.total
    songs, videos = scan_media(internal.path, "audio"), scan_media(internal.path, "video")
    assert len(songs) == 15 and len(videos) == 4
    assert is_psp_ready_audio(probe(songs[0].path)) and is_psp_ready_video(probe(videos[0].path))
    assert [m for _, m in resolve_playlist(internal.path, "audio", "Bus ride", songs)].count(None) == 1
    os.remove(songs[0].path)
    demo.disconnect()
    assert demo.devices() == [] and not os.path.isdir(internal.path)
    demo.connect("go")  # the same card comes back, with the change still on it
    assert len(scan_media(internal.path, "audio")) == 14
    assert make_plan(internal.path, card.path, ["music"]).files


def test_nearly_full_demo_card_refuses_big_files(demo, settings, tmp_path, monkeypatch):
    monkeypatch.setattr("core.demo.demo", demo)
    demo.connect("psp3000")
    demo.nearly_full = True
    engine = TransferEngine(settings, queue_path=str(tmp_path / "q.json"))
    item = item_from_file(demo.sample_files()[0], "photo")
    engine.add([item])
    done = threading.Event()
    engine.on_finished = lambda summary: done.set()
    engine.start(demo.devices()[0].path)
    assert done.wait(30)
    assert item.status == FAILED and "Not enough space" in item.error
    demo.nearly_full = False
    assert transfer.free_space(demo.devices()[0].path) > 10 ** 9
