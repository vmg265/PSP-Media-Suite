import os
import threading
import time

import pytest
from mutagen.id3 import ID3
from PIL import Image

from core import downloader, transfer
from core.media_manager import read_playlist, read_tags
from core.transcoder import convert_video, grab_frame, is_psp_ready_video, probe
from conftest import ffmpeg
from core.transfer import DONE, FAILED, QUEUED, SKIPPED, TransferEngine, TransferItem, item_from_file


@pytest.fixture
def engine(settings, tmp_path):
    e = TransferEngine(settings, queue_path=str(tmp_path / "queue.json"))
    e.summary = None
    e.finished = threading.Event()

    def on_finished(summary):
        e.summary = summary
        e.finished.set()
    e.on_finished = on_finished
    return e


def run(engine, drive, items):
    engine.finished.clear()
    engine.add(items)
    assert engine.start(str(drive))
    assert engine.finished.wait(60)


def test_psp_ready_mp3_is_not_reencoded_and_keeps_its_tags(engine, drive, samples):
    run(engine, drive, [item_from_file(str(samples / "ready.mp3"), "audio")])
    out = drive / "MUSIC" / "ready.mp3"
    assert read_tags(str(out))["title"] == "Real Title"
    assert read_tags(str(out))["artist"] == "Real Artist"
    assert probe(str(out))["streams"][0]["bit_rate"] == "128000"
    assert ID3(str(out)).version == (2, 3, 0)


def test_flac_becomes_mp3_with_artist(engine, drive, samples):
    run(engine, drive, [item_from_file(str(samples / "song.flac"), "audio")])
    out = str(drive / "MUSIC" / "song.mp3")
    assert probe(out)["streams"][0]["codec_name"] == "mp3"
    assert read_tags(out)["artist"] == "Flac Artist"
    assert read_tags(out)["title"] == "song"


def test_video_meets_psp_limits_and_keeps_its_shape(engine, drive, samples):
    run(engine, drive, [item_from_file(str(samples / "square60.mkv"), "video")])
    out = str(drive / "VIDEO" / "square60.mp4")
    v = next(s for s in probe(out)["streams"] if s["codec_type"] == "video")
    assert (v["width"], v["height"]) == (480, 272)
    assert "Baseline" in v["profile"] and v["level"] <= 30
    num, den = map(int, v["avg_frame_rate"].split("/"))
    assert num / den < 30
    # 4:3 on a 16:9 screen: the edges are black bars instead of a stretched picture.
    frame = grab_frame(out).convert("L")
    assert frame.crop((0, 0, 50, 272)).getextrema()[1] < 40
    assert frame.crop((100, 0, 380, 272)).getextrema()[1] > 150
    assert Image.open(drive / "VIDEO" / "square60.thm").size == (160, 120)


@pytest.mark.parametrize("fit", ["fit", "fill", "stretch"])
def test_full_range_phone_video_gets_standard_range(tmp_path, fit):
    source, made = tmp_path / "phone.mp4", str(tmp_path / "out.mp4")
    ffmpeg("-f", "lavfi", "-i", "color=white:s=640x480:d=1", "-vf", "scale=out_range=pc", "-pix_fmt", "yuvj420p", "-color_range", "pc", source)
    convert_video(str(source), made, fit=fit)
    info = probe(made)
    assert info["streams"][0]["pix_fmt"] == "yuv420p" and info["streams"][0].get("color_range") != "pc"
    assert is_psp_ready_video(info)
    assert min(grab_frame(made).convert("RGB").getpixel((240, 136))) > 245  # white is still white


def test_photo_is_resized_upright(engine, drive, samples):
    run(engine, drive, [item_from_file(str(samples / "tall.png"), "photo")])
    image = Image.open(drive / "PICTURE" / "tall.jpg")
    assert image.format == "JPEG" and "progressive" not in image.info
    assert image.width <= 544 and image.height <= 960


@pytest.mark.parametrize("policy, status, names", [
    ("skip", SKIPPED, {"ready.mp3"}),
    ("replace", DONE, {"ready.mp3"}),
    ("keep_both", DONE, {"ready.mp3", "ready (2).mp3"}),
])
def test_existing_files_follow_the_setting(engine, drive, samples, policy, status, names):
    (drive / "MUSIC" / "ready.mp3").write_bytes(b"old")
    engine.settings.on_conflict = policy
    item = item_from_file(str(samples / "ready.mp3"), "audio")
    run(engine, drive, [item])
    assert item.status == status
    assert set(os.listdir(drive / "MUSIC")) == names
    assert (drive / "MUSIC" / "ready.mp3").read_bytes().startswith(b"old") == (policy != "replace")


def test_same_title_from_two_sources_keeps_both(engine, drive, samples, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "ready.mp3").write_bytes((samples / "ready.mp3").read_bytes())
    run(engine, drive, [item_from_file(str(samples / "ready.mp3"), "audio"), item_from_file(str(other / "ready.mp3"), "audio")])
    assert set(os.listdir(drive / "MUSIC")) == {"ready.mp3", "ready (2).mp3"}


def test_failure_is_reported_and_does_not_stop_the_rest(engine, drive, samples, tmp_path):
    broken = tmp_path / "broken.mp3"
    broken.write_bytes(b"not music")
    bad, good = item_from_file(str(broken), "audio"), item_from_file(str(samples / "ready.mp3"), "audio")
    run(engine, drive, [bad, good])
    assert bad.status == FAILED and "Not a readable media file" in bad.error
    assert good.status == DONE
    assert engine.summary == {DONE: 1, SKIPPED: 0, FAILED: 1, "stopped": False}
    assert os.listdir(drive / "MUSIC") == ["ready.mp3"]
    engine.retry()
    assert bad.status == QUEUED and bad.error == ""


def test_full_card_fails_cleanly(engine, drive, samples, monkeypatch):
    monkeypatch.setattr(transfer, "free_space", lambda drive: 1000)
    item = item_from_file(str(samples / "ready.mp3"), "audio")
    run(engine, drive, [item])
    assert item.status == FAILED and "Not enough space" in item.error
    assert os.listdir(drive / "MUSIC") == []


def fake_youtube(monkeypatch, samples, broken=()):
    def download(url, folder, kind, browser=None, on_progress=None):
        if url in broken:
            raise RuntimeError("ERROR: [youtube] abc: Private video")
        path = os.path.join(folder, "source.flac")
        with open(path, "wb") as f:
            f.write((samples / "song.flac").read_bytes())
        return path, {}
    monkeypatch.setattr(downloader, "download", download)
    entries = [{"url": f"https://y/{n}", "title": f"Song {n}", "artist": f"Artist {n}", "thumb": ""} for n in (1, 2, 3)]
    monkeypatch.setattr(downloader, "fetch_playlist", lambda url, browser=None: ({}, entries))


def test_playlist_copies_songs_and_writes_m3u8(engine, drive, samples, monkeypatch):
    fake_youtube(monkeypatch, samples)
    item = TransferItem("audio", "Mix: 2024", "https://y/list", is_playlist=True)
    run(engine, drive, [item])
    assert item.status == DONE
    assert read_playlist(str(drive), "audio", "Mix 2024") == [f"\\MUSIC\\Song {n}.mp3" for n in (1, 2, 3)]
    assert read_tags(str(drive / "MUSIC" / "Song 2.mp3"))["artist"] == "Artist 2"
    assert read_tags(str(drive / "MUSIC" / "Song 2.mp3"))["album"] == "Mix: 2024"


def test_playlist_with_a_failed_song_is_not_reported_as_done(engine, drive, samples, monkeypatch):
    fake_youtube(monkeypatch, samples, broken=("https://y/2",))
    item = TransferItem("audio", "Mix", "https://y/list", is_playlist=True)
    run(engine, drive, [item])
    assert item.status == FAILED and item.error.startswith("1 of 3")
    assert len(read_playlist(str(drive), "audio", "Mix")) == 2
    # Retrying fetches only what is missing and completes the playlist, in order.
    fake_youtube(monkeypatch, samples)
    engine.retry()
    run(engine, drive, [])
    assert item.status == DONE
    assert read_playlist(str(drive), "audio", "Mix") == [f"\\MUSIC\\Song {n}.mp3" for n in (1, 2, 3)]


def test_stop_puts_the_item_back_and_leaves_no_partial_file(engine, drive, monkeypatch):
    started = threading.Event()

    def slow(url, folder, kind, browser=None, on_progress=None):
        started.set()
        while True:
            on_progress(0.1)
            time.sleep(0.01)
    monkeypatch.setattr(downloader, "download", slow)
    item = TransferItem("audio", "Long", "https://y/1")
    engine.add([item])
    engine.start(str(drive))
    assert started.wait(5)
    engine.stop()
    assert engine.finished.wait(5)
    assert item.status == QUEUED and item.progress == 0
    assert engine.summary["stopped"]
    assert os.listdir(drive / "MUSIC") == []


def test_queue_survives_a_restart_and_ignores_duplicates(engine, settings):
    a = TransferItem("audio", "A", "https://y/1")
    assert engine.add([a, TransferItem("audio", "A again", "https://y/1"), TransferItem("video", "A", "https://y/1")]) == 2
    again = TransferEngine(settings, queue_path=engine.queue_path)
    again.restore()
    assert [(i.title, i.kind) for i in again.items] == [("A", "audio"), ("A", "video")]
