import os

import pytest
from PIL import Image

from core import media_manager as mm
from core.backup import make_plan, run_plan
from core.config import Settings, clean_filename, format_size, format_time
from core.device import _storage_tag, Device, list_devices


@pytest.fixture
def library(drive, samples):
    song = (samples / "ready.mp3").read_bytes()
    (drive / "MUSIC" / "One.mp3").write_bytes(song)
    (drive / "MUSIC" / "Two.mp3").write_bytes(song)
    (drive / "MUSIC" / "Album").mkdir()
    (drive / "MUSIC" / "Album" / "Three.mp3").write_bytes(song)
    (drive / "MUSIC" / "._One.mp3").write_bytes(b"macOS")
    (drive / "VIDEO" / "Clip.mp4").write_bytes(b"x")
    Image.new("RGB", (160, 120), "red").save(drive / "VIDEO" / "Clip.THM", "JPEG")
    mm.write_playlist(str(drive), "audio", "Mix", ["\\MUSIC\\One.mp3", "/music/two.MP3", "\\MUSIC\\Album\\Three.mp3", "\\MUSIC\\Gone.mp3"])
    return drive


def by_name(drive, kind):
    return {m.name: m for m in mm.scan_media(str(drive), kind)}


def test_scan_finds_groups_and_skips_macos_files(library):
    songs = by_name(library, "audio")
    assert set(songs) == {"One.mp3", "Two.mp3", "Three.mp3"}
    assert songs["Three.mp3"].folder == "Album"


def test_playlist_resolves_songs_and_marks_missing(library):
    songs = mm.scan_media(str(library), "audio")
    found = mm.resolve_playlist(str(library), "audio", "Mix", songs)
    assert [m.name if m else None for _, m in found] == ["One.mp3", "Two.mp3", "Three.mp3", None]


def test_rename_updates_tag_and_playlists(library):
    mm.rename_media(str(library), by_name(library, "audio")["Two.mp3"], "Second/Song")
    assert (library / "MUSIC" / "SecondSong.mp3").exists()
    assert mm.read_tags(str(library / "MUSIC" / "SecondSong.mp3"))["title"] == "SecondSong"
    assert mm.read_playlist(str(library), "audio", "Mix")[1] == "\\MUSIC\\SecondSong.mp3"


def test_rename_never_overwrites(library):
    with pytest.raises(FileExistsError):
        mm.rename_media(str(library), by_name(library, "audio")["One.mp3"], "Two")
    assert (library / "MUSIC" / "One.mp3").exists()


def test_rename_and_delete_video_take_the_thumbnail_along(library):
    mm.rename_media(str(library), by_name(library, "video")["Clip.mp4"], "Movie")
    assert (library / "VIDEO" / "Movie.THM").exists()
    mm.delete_media(str(library), [by_name(library, "video")["Movie.mp4"]])
    assert os.listdir(library / "VIDEO") == []


def test_delete_removes_songs_from_playlists(library):
    mm.delete_media(str(library), [by_name(library, "audio")["Two.mp3"], by_name(library, "audio")["Three.mp3"]])
    assert mm.read_playlist(str(library), "audio", "Mix") == ["\\MUSIC\\One.mp3", "\\MUSIC\\Gone.mp3"]


def test_covers_round_trip(library):
    song, clip = by_name(library, "audio")["One.mp3"], by_name(library, "video")["Clip.mp4"]
    assert mm.load_cover(song.path, "audio") is None
    for media in (song, clip):
        mm.set_cover(media.path, media.kind, Image.new("RGB", (900, 500), "blue"))
        r, g, b = mm.load_cover(media.path, media.kind).convert("RGB").getpixel((50, 50))
        assert b > 200 and r < 60
    assert mm.read_tags(song.path)["artist"] == "Real Artist"


def test_playlist_create_rename_refuse_duplicates(library):
    mm.create_playlist(str(library), "audio", "New")
    with pytest.raises(FileExistsError):
        mm.create_playlist(str(library), "audio", "Mix")
    with pytest.raises(FileExistsError):
        mm.rename_playlist(str(library), "audio", "New", "Mix")
    assert mm.list_playlists(str(library), "audio") == ["Mix", "New"]


def test_backup_then_restore_copies_only_what_is_missing(library, tmp_path):
    (library / "PSP" / "SAVEDATA" / "GAME01").mkdir()
    save = library / "PSP" / "SAVEDATA" / "GAME01" / "DATA.BIN"
    save.write_bytes(b"1111")
    computer = str(tmp_path / "backup")
    keys = ["music", "video", "photo", "playlist", "saves"]
    plan = make_plan(str(library), computer, keys)
    assert len(plan.files) == 7 and plan.present == 0
    assert run_plan(plan) == 7
    assert make_plan(str(library), computer, keys).files == []

    # A save that changed without changing size is still picked up.
    save.write_bytes(b"2222")
    later = os.stat(save).st_mtime + 90
    os.utime(save, (later, later))
    plan = make_plan(str(library), computer, keys)
    assert [os.path.basename(f[0]) for f in plan.files] == ["DATA.BIN"] and plan.changed == 1
    # ...but an older backup never replaces the newer save on a restore.
    assert make_plan(computer, str(library), keys).files == []

    (library / "MUSIC" / "One.mp3").unlink()
    assert [os.path.basename(f[0]) for f in make_plan(computer, str(library), ["music"]).files] == ["One.mp3"]


def test_settings_round_trip_and_read_v1_file(tmp_path):
    path = str(tmp_path / "prefs.json")
    with open(path, "w") as f:
        f.write('{"browser": "Firefox", "dark_mode": false, "parallel_jobs": "many"}')
    s = Settings.load(path)
    assert (s.browser, s.dark_mode, s.parallel_jobs) == ("Firefox", False, 2)
    s.remember_search("abba")
    s.remember_search("ABBA")
    s.save(path)
    assert Settings.load(path).recent_searches == ["ABBA"]


def test_formatting():
    assert clean_filename('AC/DC: "Back" in Black?...') == "ACDC Back in Black"
    assert clean_filename("宇多田ヒカル - First Love") == "宇多田ヒカル - First Love"
    assert clean_filename("???") == "Untitled"
    assert [format_time(s) for s in (0, None, 61, 3725)] == ["", "", "1:01", "1:02:05"]
    assert [format_size(n) for n in (500, 2048, 5 * 1024 ** 2, 3 * 1024 ** 3)] == ["500 B", "2 KB", "5.0 MB", "3.0 GB"]


def test_psp_go_storages_are_told_apart(drive):
    gb = 1024 ** 3
    go, card = Device("/a", "disk", int(14.6 * gb)), Device("/b", "disk1", 7 * gb)
    assert _storage_tag(go, [card]) == "Internal"
    assert _storage_tag(card, [go]) == "Memory Stick"
    assert str(drive) in [d.path for d in list_devices([str(drive)])]
