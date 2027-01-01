"""Drives the real window, without a display, against a fake memory card."""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PIL import Image  # noqa: E402
from PySide6.QtCore import QEvent, QMimeData, QPointF, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QColor, QDropEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from core import downloader, media_manager  # noqa: E402
from core.config import Settings  # noqa: E402
from ui import widgets  # noqa: E402
from ui.theme import COLOURS, accent_colors, contrast, ground_colors, theme  # noqa: E402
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
    assert window.dock.all.text() == "Queue (4)"
    window.dock.sync.click()
    assert window.dock.sync.text() == "Stop"
    wait(lambda: not state.engine.running and len(state.library["audio"]) == 5, 60)
    assert all(i.finished for i in state.engine.items)
    assert window.dock.all.text() == "Queue (0)" and not window.dock.sync.isEnabled()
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
    button = second.buttons["audio"]
    button.click()
    wait(lambda: not button.isEnabled())
    assert [(i.title, i.kind) for i in window.state.engine.items] == [("Other", "audio")]
    assert second.buttons["video"].isEnabled()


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
    assert not window.dock.sync.isEnabled()
    assert not window.pages["backup"].save_button.isEnabled()


def test_every_page_recoloured_and_narrow(window):
    for colour in ("month", "yellow"):
        window.state.set_wave_colour(colour)
        for key in window.pages:
            window.go(key)
            assert not window.grab().isNull()
    window.resize(900, 620)
    QApplication.processEvents()
    page = window.pages["audio"]
    window.go("audio")
    QApplication.processEvents()
    controls = (page.total, page.find, page.options)
    assert all(w.isVisible() for w in controls)
    assert all(a.geometry().right() < b.geometry().left() for a, b in zip(controls, controls[1:]))
    bar = window.crossbar
    assert bar.items["playlists"].geometry().right() < bar.more.geometry().left()
    assert bar.more.geometry().right() <= window.width()


def pick(menu, text):
    next(a for a in menu.actions() if a.text() == text).trigger()


def test_more_holds_the_other_pages(window):
    bar = window.crossbar
    assert [a.text() for a in bar.more_menu().actions()] == ["Backup", "Wireless", "Settings"]
    pick(bar.more_menu(), "Wireless")
    assert window.stack.currentWidget() is window.pages["wireless"] and bar.more.isChecked()
    window.go("audio")
    # Closing the menu without choosing keeps Music marked.
    opened = []

    def dismiss():
        menu = QApplication.activePopupWidget()
        opened.append(menu)
        menu.close()
    QTimer.singleShot(50, dismiss)
    bar.more.click()
    assert opened
    assert bar.items["audio"].isChecked() and not bar.more.isChecked()


def test_library_options_sort_and_change_the_layout(window):
    page = window.pages["audio"]
    window.go("audio")
    os.utime(page.view.media_model.files[1].path, (1, 1))
    window.state.refresh("audio")
    wait(lambda: "audio" not in window.state.loading)
    oldest = min(page.view.media_model.files, key=lambda f: f.mtime).stem
    pick(page.options_menu(), "Oldest first")
    assert page.view.media_model.files[0].stem == oldest
    assert [a.text() for a in page.options_menu().actions() if a.isChecked()] == ["Oldest first", "Grid"]
    pick(page.options_menu(), "List")
    assert not page.view.grid and window.state.settings.library_view == "list"


def test_queue_panel_opens_and_closes(window, samples):
    window.state.queue_files([str(samples / "ready.mp3")])
    wait(lambda: window.state.engine.items)
    assert not window.queue.isVisible()
    window.dock.all.click()
    assert window.queue.isVisible() and len(window.queue._rows) == 1
    window.state.engine.clear()
    wait(lambda: not window.queue.isVisible())


def test_sync_button_fits_everything_it_says(window):
    window.resize(900, 620)
    for text in ("Sync", "Try again", "Stopping…", "Stop"):
        window.dock.sync.setText(text)
        QApplication.processEvents()
        assert window.dock.sync.sizeHint().width() <= window.dock.sync.width(), text


def test_seven_clicks_unlock_developer_mode(window):
    logo = window.crossbar.logo

    def listed():
        return "Developer" in [a.text() for a in window.crossbar.more_menu().actions()]
    for _ in range(6):
        logo.click()
    assert not window.state.settings.developer and "1 more click" in window.toast._text.text()
    logo.click()
    assert window.state.settings.developer and listed()
    assert window.stack.currentWidget() is window.pages["developer"]
    window.state.set_developer(False)
    assert not listed() and window.stack.currentWidget() is window.pages["settings"]


def test_demo_psp_can_be_pulled_out_during_a_sync(window, tmp_path, monkeypatch):
    from core import demo as module
    monkeypatch.setattr(module.demo, "root", str(tmp_path / "demo"))
    state = window.state
    window.pages["developer"]._pick("psp3000")
    wait(lambda: state.device and state.device.demo and len(state.library["audio"]) == 15, 40)
    assert state.device.name == "PSP-3000"
    state.queue_files([p for p in module.demo.sample_files() if p.endswith((".flac", ".mp4"))])
    wait(lambda: len(state.engine.items) == 3)
    state.sync()
    wait(lambda: any(i.stage == "Converting" for i in state.engine.items))
    window.pages["developer"].pull.click()
    wait(lambda: not state.engine.running, 40)
    assert {i.error for i in state.engine.items if i.status == "failed"} == {"The PSP was disconnected during the transfer."}
    wait(lambda: not state.device.demo)


def test_every_background_keeps_white_text_readable():
    for key in COLOURS:
        for shade in ground_colors(key):
            assert contrast(shade, "#ffffff") >= 4.5, key
        theme.apply(key, notify=False)
        for ground in ("bg", "surface", "raised"):
            for ink in ("text", "muted"):
                assert contrast(getattr(theme, ground), getattr(theme, ink)) >= 4.5, (key, ground, ink)


def test_accent_follows_the_background_and_stands_out():
    for key, (_, hue, _) in COLOURS.items():
        theme.apply(key, notify=False)
        for accent in accent_colors(key):
            turn = abs(QColor(accent).hslHue() - hue)
            assert min(turn, 360 - turn) <= 3, key
            assert contrast(accent, theme.on_accent) >= 7, key
        assert theme.accent == accent_colors(key)[0]
        for ground in (*theme.ground, theme.surface, theme.dock):
            assert contrast(theme.accent, ground) >= 4, (key, ground)
    assert len({accent_colors(key)[0] for key in COLOURS}) == len(COLOURS)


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
