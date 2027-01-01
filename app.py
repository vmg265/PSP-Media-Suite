"""PSP Media Suite: copy music, videos, photos and playlists onto a PSP."""

import os
import sys

from PySide6.QtWidgets import QApplication

from core.config import APP_NAME


def restore_library_path():
    """Undo PyInstaller's LD_LIBRARY_PATH for programs we start.

    The file manager and the eject tool belong to the system, and break when
    they load the libraries bundled with this app.
    """
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
        original = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        os.environ.pop("LD_LIBRARY_PATH", None)
        if original:
            os.environ["LD_LIBRARY_PATH"] = original


def main():
    restore_library_path()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    # The name of our menu entry. The desktop uses it to tell this window from an older version's.
    app.setDesktopFileName(os.environ.get("PSPMS_MENU_ENTRY", "psp-media-suite"))
    app.setStyle("Fusion")  # the same on every system, so the style sheet looks right everywhere

    from ui.main_window import MainWindow
    from ui.state import AppState
    from ui.theme import load_fonts
    app.setFont(load_fonts())
    state = AppState()
    window = MainWindow(state)
    window.show()
    state.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
