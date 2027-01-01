"""Drives the real window, without a display, against a fake memory card."""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PIL import Image  # noqa: E402
from PySide6.QtCore import QEvent, QMimeData, QPointF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QColor, QDropEvent, QFontInfo, QFontMetricsF  # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QScrollArea  # noqa: E402

from core import downloader, media_manager  # noqa: E402
from core.config import Settings  # noqa: E402
from ui import widgets  # noqa: E402
from ui.nav import SettingsLinks  # noqa: E402
from ui.scale import LAPTOP, LARGEST, SMALLEST, scale_for  # noqa: E402
from ui.theme import COLOURS, accent_colors, contrast, font, ground_colors, ink_colors, load_fonts, luminance, px, theme  # noqa: E402
from ui.pages import library as library_page, playlists as playlists_page  # noqa: E402


@pytest.fixture(scope="session")
def qt():
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setFont(load_fonts())  # layouts depend on the real letters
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
    assert window.dock.all.text() == "4 waiting"
    window.dock.sync.click()
    assert window.dock.sync.text() == "Stop"
    queue = window.pages["queue"]
    assert window.stack.currentWidget() is queue and queue.title.text().endswith("%")
    wait(lambda: not state.engine.running and len(state.library["audio"]) == 5, 60)
    assert all(i.finished for i in state.engine.items)
    assert window.dock.all.text() == "All copied" and not window.dock.sync.isEnabled()
    wait(lambda: queue.title.text() == "Queue")
    assert (drive / "VIDEO" / "square60.mp4").exists() and (drive / "PICTURE" / "tall.jpg").exists()
    assert "5 songs" in window.pages["audio"].about.text()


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
    window.resize(820, 560)
    QApplication.processEvents()
    page = window.pages["audio"]
    window.go("audio")
    QApplication.processEvents()
    assert all(w.isVisible() for w in (page.about, page.find, page.options))
    select(page, "One")
    QApplication.processEvents()
    side = page._side.contentsRect()
    for w in (page.b_playlist, page.b_cover, page.b_rename, page.b_delete):
        assert w.isVisible() and side.contains(w.mapTo(page._side, w.rect().bottomRight())), w.text()
    words = list(window.nav.items.values())
    assert all(a.geometry().right() < b.geometry().left() for a, b in zip(words, words[1:]))
    assert words[-1].geometry().right() <= window.width()


def test_big_titles_fit_their_column(window):
    for size in ((900, 620), (1320, 820), (1900, 1000)):
        window.resize(*size)
        for key, page in window.pages.items():
            window.go(key)
            QApplication.processEvents()
            letters = QFontMetricsF(font(page.title._size, 700, display=True))
            assert letters.horizontalAdvance(page.title.text()) <= page.title.width() + 1, (size, key)


def choices_fit(page):
    for box in page.findChildren(QComboBox):
        longest = max(box.fontMetrics().horizontalAdvance(box.itemText(n)) for n in range(box.count()))
        assert longest + px(48) <= box.width(), (box.accessibleName(), theme.scale)


def test_nothing_runs_off_the_side_of_a_small_window(window, monkeypatch):
    window.state.set_developer(True)
    window.resize(820, 560)
    window.pages["wireless"].address.setText("http://192.168.100.100:8080")
    window.pages["wireless"].address.show()
    for key in ("settings", "backup", "wireless", "developer"):
        window.go(key)
        QApplication.processEvents()
        scroll = window.pages[key].findChild(QScrollArea)
        assert scroll.widget().minimumSizeHint().width() <= scroll.viewport().width(), key
        choices_fit(window.pages[key])
    window.go("audio")
    page = window.pages["audio"]
    monkeypatch.setattr(media_manager.MediaFile, "stem", "A Song Title So Long That It Never Fits on One Line of Anything")
    select(page, *{f.stem for f in page.view.media_model.files[:1]})
    page.view.clearSelection()
    page.view.selectionModel().select(page.view.media_model.index(0, 0), page.view.selectionModel().SelectionFlag.Select)
    text = page.selected_text
    assert text.text().endswith("…")
    wait(lambda: text.heightForWidth(text.width()) <= text.height(), 2)  # the layout settles in a few passes


def test_scale_suits_laptops_and_grows_slowly():
    assert scale_for(820, 560) == scale_for(1390, 752) == scale_for(1320, 820) == SMALLEST
    sizes = [(1920, 1080), (2560, 1440), (3840, 2160)]
    scales = [scale_for(*size) for size in sizes]
    assert scales == sorted(set(scales)) and scales[-1] <= LARGEST
    for scale, (w, h) in zip(scales, sizes):
        assert scale / SMALLEST < min(w / LAPTOP[0], h / LAPTOP[1])  # the rest goes to showing more
    assert scale_for(3440, 1440) == scale_for(2560, 1440)


def test_text_has_an_ordinary_size_on_a_laptop(window):
    window.resize(1390, 752)
    wait(lambda: theme.scale == SMALLEST)
    page = window.pages["audio"]
    sizes = {w.font().pixelSize() for w in (page.about, page.b_rename, window.nav.items["audio"], window.dock.sync, window.dock.all)}
    assert min(sizes) >= 12 and max(sizes) <= 15
    assert page.title._size <= 52
    assert page.view.viewport().width() // page.view.cell_size().width() >= 6


def everything_fits(window):
    for key, page in window.pages.items():
        window.go(key)
        QApplication.processEvents()
        letters = QFontMetricsF(font(page.title._size, 700, display=True))
        assert letters.horizontalAdvance(page.title.text()) <= page.title.width() + 1, key
        scroll = page.findChild(QScrollArea)
        if scroll:
            assert scroll.widget().minimumSizeHint().width() <= scroll.viewport().width(), key
        choices_fit(page)


def test_large_windows_use_their_room_and_shrink_back(window):
    audio, settings, backup = window.pages["audio"], window.pages["settings"], window.pages["backup"]

    def resize(w, h):
        window.resize(w, h)
        wait(lambda: theme.scale == scale_for(w, h))
        everything_fits(window)
        row = audio.view.viewport().width() // audio.view.cell_size().width()
        columns = {c.mapTo(settings, c.rect().topLeft()).x() for c in settings.findChildren(widgets.Card)}
        return row, len(columns), window.dock.height(), window.dock.sync.font().pixelSize()
    small = resize(820, 560)
    assert small[1] == 1
    large = resize(2560, 1440)
    assert large[0] > small[0] and large[1] == 2 and large[2] > small[2] and large[3] > small[3]
    assert backup.status_card.isHidden()  # moving cards between columns must not reveal it
    assert resize(3440, 1440)[0] > large[0]
    resize(1920, 1080)
    assert resize(820, 560) == small


def test_size_setting_applies_at_once_and_fits_the_smallest_window(window):
    window.resize(820, 560)
    wait(lambda: theme.scale == SMALLEST)
    box = next(b for b in window.pages["settings"].findChildren(QComboBox) if b.accessibleName() == "Text and button size")
    assert box.currentText() == "Normal"
    usual = window.dock.sync.font().pixelSize()
    for n in range(box.count()):
        box.setCurrentIndex(n)
        assert theme.scale == scale_for(820, 560, window.state.settings.interface_size)
        everything_fits(window)
    assert box.currentText() == "Largest" and window.dock.sync.font().pixelSize() > usual
    assert scale_for(1390, 752, 1.3) == pytest.approx(SMALLEST * 1.3)  # held back only where there is no room


def pick(menu, text):
    next(a for a in menu.actions() if a.text() == text).trigger()


def test_settings_pages_link_to_each_other(window):
    window.nav.items["settings"].click()
    assert window.stack.currentWidget() is window.pages["settings"]
    links = window.pages["settings"]._side.findChild(SettingsLinks)
    assert [b.text() for b in links.items.values() if b.isVisible()] == ["General", "Backup", "Wireless"]
    links.items["wireless"].click()
    assert window.stack.currentWidget() is window.pages["wireless"]
    assert window.nav.items["settings"].isChecked() and not window.nav.items["audio"].isChecked()
    assert links.items["settings"].isChecked() and not links.items["wireless"].isChecked()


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


def test_queue_page_lists_and_clears(window, samples):
    window.state.queue_files([str(samples / "ready.mp3")])
    wait(lambda: window.state.engine.items)
    page = window.pages["queue"]
    window.dock.all.click()
    assert window.stack.currentWidget() is page and len(page._rows) == 1
    assert page.about.text() == "1 waiting" and not any(b.isChecked() for b in window.nav.items.values())
    row = next(iter(page._rows.values()))
    assert row.bar.isHidden()
    pick(row.menu(), "Remove")
    wait(lambda: not page._rows)
    assert page.stack.currentIndex() == 1 and window.dock.all.isHidden()


def test_sync_button_fits_everything_it_says(window):
    window.resize(820, 560)
    for text in ("Sync", "Try again", "Stopping…", "Stop"):
        window.dock.sync.setText(text)
        QApplication.processEvents()
        assert window.dock.sync.sizeHint().width() <= window.dock.sync.width(), text


def test_seven_clicks_unlock_developer_mode(window):
    version = window.pages["settings"].version

    def listed():
        return not window.pages["settings"]._side.findChild(SettingsLinks).items["developer"].isHidden()
    for _ in range(6):
        version.click()
    assert not window.state.settings.developer and "1 more click" in window.toast._text.text()
    version.click()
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


def test_bundled_fonts_are_the_ones_used(qt):
    assert QFontInfo(font()).family().startswith("Google Sans Flex")
    assert QFontInfo(font(100, 700, display=True)).family().startswith("Google Sans Flex Condensed")
    narrow, normal = (QFontMetricsF(font(100, 700, display=d)).horizontalAdvance("Playlists") for d in (True, False))
    assert narrow < normal * 0.8


def test_text_is_readable_on_every_background():
    for key in COLOURS:
        theme.apply(key, notify=False)
        for ground in ("bg", "deep", "deeper", "panel"):
            assert contrast(getattr(theme, ground), theme.text) >= 7, (key, ground)
            assert contrast(getattr(theme, ground), theme.muted) >= 4.5, (key, ground)
        for ground in ("bg", "deep", "panel"):
            for ink in ("good", "bad", "accent"):
                assert contrast(getattr(theme, ground), getattr(theme, ink)) >= 4.5, (key, ground, ink)
        assert contrast(theme.accent, theme.on_accent) >= 7, key


def test_every_colour_is_a_step_of_the_background():
    for key, (_, hue, _) in COLOURS.items():
        for color in (*ground_colors(key), *ink_colors(key), *accent_colors(key)):
            turn = abs(QColor(color).hslHue() - hue)
            assert min(turn, 360 - turn) <= 8, (key, color)
        assert all(luminance(color) >= 0.54 for color in ground_colors(key)), key  # pastels stay light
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
