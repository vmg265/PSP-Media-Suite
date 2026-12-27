"""Drives the real window, without a display, against a fake memory card."""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PIL import Image  # noqa: E402
from PySide6.QtCore import QEvent, QMimeData, QPointF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDropEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from core import downloader, media_manager  # noqa: E402
from core.config import Settings  # noqa: E402
from ui import widgets  # noqa: E402
from ui.pages import library as library_page, playlists as playlists_page  # noqa: E402


@pytest.fixture(scope="session")
def qt():
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    return app


def wait(condition, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        QApplication.processEvents()
        if condition():
            return
        time.sleep(0.005)
    raise AssertionError("timed out")


@pytest.fixture
def window(qt, drive, samples, tmp_path, monkeypatch):
    from ui.main_window import MainWindow
    from ui.state import AppState
    for name in ("One", "Two", "Three"):
        (drive / "MUSIC" / f"{name}.mp3").write_bytes((samples / "ready.mp3").read_bytes())
    media_manager.write_playlist(str(drive), "audio", "Mix", ["\\MUSIC\\One.mp3", "\\MUSIC\\Two.mp3", "\\MUSIC\\Gone.mp3"])
    settings = Settings(custom_folders=[str(drive)], backup_dir=str(tmp_path / "backup"))
    monkeypatch.setattr(Settings, "save", lambda self, path=None: None)
    state = AppState(settings, queue_path=str(tmp_path / "queue.json"))
    monkeypatch.setattr("ui.state.list_devices", lambda folders: [d for d in _devices(folders) if d.custom])
    w = MainWindow(state)
    w.show()
    state.start()
    wait(lambda: state.device and len(state.library["audio"]) == 3)
    yield w
    state.shutdown()
    w.hide()
    w.deleteLater()
    # Without an event loop, closed windows would pile up and slow every later test down.
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _devices(folders):
    from core.device import _describe
    return [_describe(f, custom=True) for f in folders if os.path.isdir(f)]


def select(page, *names):
    page.view.clearSelection()
    for row, f in enumerate(page.view.media_model.files):
        if f.stem in names:
            page.view.selectionModel().select(page.view.media_model.index(row, 0),
                                              page.view.selectionModel().SelectionFlag.Select)


def test_drop_sync_and_see_it_in_the_library(window, samples, drive):
    state = window.state
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(samples))])
    window.dropEvent(QDropEvent(QPointF(9, 9), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                                Qt.KeyboardModifier.NoModifier, QEvent.Type.Drop))
    wait(lambda: len(state.engine.items) == 4)
    assert window.transfers.heading.text() == "Queue (4)"
    window.transfers.sync.click()
    assert window.transfers.sync.text() == "Stop"
    wait(lambda: not state.engine.running and len(state.library["audio"]) == 5, 60)
    assert all(i.finished for i in state.engine.items)
    assert window.transfers.summary.text() == "Everything is on your PSP"
    assert (drive / "VIDEO" / "square60.mp4").exists() and (drive / "PICTURE" / "tall.jpg").exists()
    assert "5 songs" in window.pages["audio"].total.text()


def test_search_adds_to_queue_once_and_marks_what_is_there(window, monkeypatch):
    def entry(n, title):
        return {"url": f"https://y/{n}", "title": title, "artist": "A & B", "duration": 61, "thumb": "",
                "is_playlist": False, "count": 0}
    monkeypatch.setattr(downloader, "search", lambda q, b, limit: {
        "playlist": None, "entries": [entry(1, "One"), entry(2, "Other")], "more": False})
    page = window.pages["discover"]
    page.search("anything")
    wait(lambda: page._shown == 2)
    first, second = page.results.itemAt(0).widget(), page.results.itemAt(1).widget()
    assert first.there.text() == "On your PSP" and second.there.text() == ""
    button = second.buttons["audio"][0]
    button.click()
    wait(lambda: not button.isEnabled())
    assert [(i.title, i.kind) for i in window.state.engine.items] == [("Other", "audio")]
    assert second.buttons["video"][0].isEnabled()


def test_search_error_says_what_to_do(window, monkeypatch):
    def fail(*args):
        raise RuntimeError("ERROR: Sign in to confirm you're not a bot")
    monkeypatch.setattr(downloader, "search", fail)
    page = window.pages["discover"]
    page.search("x")
    wait(lambda: page.stack.currentWidget() is page.message)
    assert "Settings" in page.message.text.text()


def test_filter_rename_and_delete(window, drive, monkeypatch):
    page = window.pages["audio"]
    window.go("audio")
    page.find.setText("tw")
    assert [f.stem for f in page.view.media_model.files] == ["Two"]
    page.find.setText("")
    select(page, "Two")
    assert page.actions.isVisible()
    monkeypatch.setattr(library_page, "ask_text", lambda *a, **k: "Renamed")
    page.rename()
    wait(lambda: "Renamed" in [f.stem for f in page.view.media_model.files])
    select(page, "Renamed", "One")
    asked = []
    monkeypatch.setattr(library_page, "confirm", lambda parent, title, *a, **k: asked.append(title) or True)
    page.delete()
    wait(lambda: [f.stem for f in page.view.media_model.files] == ["Three"])
    assert asked == ["Delete 2 songs?"]
    assert media_manager.read_playlist(str(drive), "audio", "Mix") == ["\\MUSIC\\Gone.mp3"]


def test_playlist_shows_missing_reorders_and_adds(window, drive, monkeypatch):
    page = window.pages["playlists"]
    window.go("playlists")
    assert page.playlist_info.text() == "3 songs, 1 missing"
    page.tracks.item(0).setSelected(True)
    page._move(1)
    assert media_manager.read_playlist(str(drive), "audio", "Mix")[:2] == ["\\MUSIC\\Two.mp3", "\\MUSIC\\One.mp3"]

    def tick_all(dialog):
        dialog.list.item(0).setCheckState(Qt.CheckState.Checked)
        assert dialog.action.text() == "Add 1 song"
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(playlists_page.PickMedia, "exec", tick_all)
    page.add_media()
    assert media_manager.read_playlist(str(drive), "audio", "Mix")[-1] == "\\MUSIC\\Three.mp3"


def test_backup_page_copies(window, tmp_path, monkeypatch):
    monkeypatch.setattr("ui.pages.backup.confirm", lambda *a, **k: True)
    page = window.pages["backup"]
    page.save_button.click()
    wait(lambda: not page.running)
    assert (tmp_path / "backup" / "MUSIC" / "One.mp3").exists()
    assert page.status.full_text().startswith("Done. 4 files")
    page.save_button.click()
    wait(lambda: not page.running)
    assert page.status.full_text().startswith("Nothing to copy")


def test_unplugging_clears_the_library(window):
    window.state.settings.custom_folders = []
    window.state.poll_devices()
    wait(lambda: window.state.device is None)
    assert window.pages["audio"].empty.title.text() == "Connect your PSP"
    assert not window.transfers.sync.isEnabled()
    assert not window.pages["backup"].save_button.isEnabled()


def test_every_page_in_both_themes_and_narrow(window):
    for dark in (True, False):
        window.state.set_theme(dark=dark, accent="month")
        for key in window.pages:
            window.go(key)
            assert not window.grab().isNull()
    window.resize(900, 620)
    QApplication.processEvents()
    page = window.pages["audio"]
    window.go("audio")
    QApplication.processEvents()
    controls = [w for w in (page.find, page.sort, page.layout_button) if w.isVisible()]
    assert all(a.geometry().right() < b.geometry().left() for a, b in zip(controls, controls[1:]))
    assert not window.transfers.isVisible()
    window._toggle_panel()
    assert window.transfers.isVisible()


def test_crop_covers_the_frame_and_keeps_the_ratio(qt):
    from ui.cover_editor import CropView
    view = CropView(4 / 3)
    view.set_picture(Image.new("RGB", (1000, 400)))
    view.set_zoom(2)
    view.offset = QPointF(9999, -9999)
    view._keep_inside()
    w, h = view.result().size
    assert abs(w / h - 4 / 3) < 0.02 and h == pytest.approx(200, abs=2)


def test_text_from_the_internet_is_never_read_as_markup(qt):
    assert widgets.label("<b>x</b>").textFormat() == Qt.TextFormat.PlainText
    assert widgets.Button("A & B").text() == "A && B"
