import threading
import tkinter as tk
import webbrowser

from core import updater
from ui.components import create_flat_btn
from ui.theme import Theme, FONT_BODY

CHECK_INTERVAL_MS = 24 * 60 * 60 * 1000

class UpdateBar(tk.Frame):
    """Notification strip that appears when a new version is out, and installs it."""

    def __init__(self, parent, after_widget, on_log, is_busy, on_restart):
        super().__init__(parent, bg=Theme.SURFACE2)
        self.after_widget = after_widget
        self.on_log = on_log
        self.is_busy = is_busy
        self.on_restart = on_restart
        self.update_info = None
        self.working = False   # Checking or installing right now
        self.installed = False
        self.dismissed = None  # Version the user closed the notice for
        self.after(3000, self._auto_check)

    def _auto_check(self):
        self.check()
        self.after(CHECK_INTERVAL_MS, self._auto_check)

    def check(self, manual=False):
        """Looks for an update in the background. A manual check also reports 'up to date' and errors."""
        if self.working or self.installed:
            if manual:
                self._place()
            return
        self.working = True
        if manual:
            self._show("Checking for updates…")
        threading.Thread(target=self._check, args=(manual,), daemon=True).start()

    def _check(self, manual):
        updater.remove_old_version()
        try:
            found, error = updater.check_for_update(), None
        except Exception as e:
            found, error = None, e
        self.after(0, lambda: self._checked(found, error, manual))

    def _checked(self, found, error, manual):
        self.working = False
        if found:
            self.update_info = found
            if manual or found["version"] != self.dismissed:
                self.on_log(f"Update available: {found['version']}")
                self._offer(f"PSP Media Suite {found['version']} is available")
        elif manual:
            self._show("Couldn't check for updates. Check your internet connection." if error
                       else f"You have the latest version ({updater.APP_VERSION})")

    def _offer(self, text):
        page = self.update_info["page"]
        buttons = [("What's new", lambda: webbrowser.open(page))]
        if updater.get_install_path():
            buttons.insert(0, ("Update now", self._install))
        self._show(text, buttons)

    def _install(self):
        self.working = True
        self._show(f"Downloading {self.update_info['version']}…", closable=False)
        threading.Thread(target=self._run_install, daemon=True).start()

    def _run_install(self):
        shown = -1

        def progress(pct):
            nonlocal shown
            if pct != shown:
                shown = pct
                text = f"Downloading {self.update_info['version']}… {pct}%" if pct < 99 else "Checking and installing…"
                self.after(0, lambda: self.label.config(text=text))
        try:
            updater.install_update(self.update_info, progress)
            error = None
        except Exception as e:
            error = str(e)
        self.after(0, lambda: self._install_done(error))

    def _install_done(self, error):
        self.working = False
        if error:
            self.on_log(f"Update failed: {error}")
            self._offer(error)
            return
        self.installed = True
        self.on_log(f"Updated to {self.update_info['version']}")
        self._show(f"{self.update_info['version']} is installed. Restart the app to use it.",
                   [("Restart now", self._restart)])

    def _restart(self):
        if self.is_busy():
            self.label.config(text="Please wait for the current sync to finish, then restart.")
            return
        self.on_restart()

    def _show(self, text, buttons=(), closable=True):
        for child in self.winfo_children():
            child.destroy()
        self.label = tk.Label(self, text=text, font=FONT_BODY, fg=Theme.TEXT, bg=Theme.SURFACE2, anchor="w")
        self.label.pack(side="left", padx=(16, 12), pady=6)
        for i, (label, command) in enumerate(buttons):
            create_flat_btn(self, label, bg=Theme.ACCENT if i == 0 else Theme.SURFACE, hover_bg=Theme.BORDER,
                            fg="#ffffff" if i == 0 else Theme.TEXT, command=command,
                            font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6), pady=6)
        if closable:
            create_flat_btn(self, icon_name="close", bg=Theme.SURFACE2, command=self._dismiss,
                            padx=8).pack(side="right", padx=(0, 10))
        self._place()

    def _place(self):
        self.pack(fill="x", after=self.after_widget)

    def _dismiss(self):
        if self.update_info:
            self.dismissed = self.update_info["version"]
        self.pack_forget()
