"""App-wide constants, saved settings and small formatting helpers."""

import json
import os
import socket
import sys
from dataclasses import asdict, dataclass, field, fields

APP_NAME = "PSP Media Suite"
APP_VERSION = "v2.0.0-alpha.1"

# Same file v1 used, so existing cookie and theme choices carry over.
CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".psp_media_suite_prefs.json")
STATE_DIR = os.path.join(os.path.expanduser("~"), ".psp_media_suite")
QUEUE_PATH = os.path.join(STATE_DIR, "queue.json")
LOG_PATH = os.path.join(os.path.expanduser("~"), ".psp_media_suite.log")

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_resource_path(relative_path):
    """Path to a bundled resource, both from source and from a PyInstaller build."""
    return os.path.join(getattr(sys, "_MEIPASS", ROOT_DIR), relative_path)


def get_local_ip():
    """The LAN address other devices can reach this computer on."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))  # UDP: picks a route, sends nothing
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


@dataclass
class Settings:
    browser: str = "None"            # browser to borrow YouTube cookies from
    theme: str = "wave"              # wave | white | black
    accent: str = "month"            # a key of ui.theme.COLOURS, or "month"
    video_quality: str = "standard"  # a key of core.transcoder.VIDEO_QUALITIES
    video_fit: str = "fit"           # fit | fill | stretch
    audio_bitrate: int = 192
    on_conflict: str = "skip"        # skip | replace | keep_both
    parallel_jobs: int = 2
    server_port: int = 8080
    library_view: str = "grid"       # grid | list
    backup_dir: str = ""
    custom_folders: list = field(default_factory=list)
    recent_searches: list = field(default_factory=list)
    developer: bool = False          # unlocked by clicking the logo seven times

    @classmethod
    def load(cls, path=None):
        settings = cls()
        try:
            with open(path or CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return settings
        if not isinstance(data, dict):
            return settings
        if data.get("dark_mode") is False:  # someone who chose the light theme in v1
            settings.theme = "white"
        for f in fields(cls):
            # Ignore values of the wrong type rather than failing to start.
            if f.name in data and type(data[f.name]) is type(getattr(settings, f.name)):
                setattr(settings, f.name, data[f.name])
        return settings

    def save(self, path=None):
        path = path or CONFIG_PATH
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2)
        os.replace(tmp, path)

    def remember_search(self, query, limit=8):
        rest = [q for q in self.recent_searches if q.lower() != query.lower()]
        self.recent_searches = [query, *rest][:limit]


def clean_filename(name, max_len=100):
    """Turn a title into a name that is safe on the PSP's FAT storage.

    Ordinary titles must give the same result as v1, so that songs v1 copied
    are still recognised as being on the PSP.
    """
    safe = "".join(x for x in name if x.isalnum() or x in " .-_")
    return safe[:max_len].strip().rstrip(". ") or "Untitled"


def format_time(seconds):
    """Seconds as 'M:SS' or 'H:MM:SS'; empty when unknown."""
    try:
        s = int(seconds or 0)
    except (TypeError, ValueError):
        return ""
    if s <= 0:
        return ""
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def format_size(num_bytes):
    """Bytes as a short human-readable size."""
    size = float(num_bytes or 0)
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit != "MB" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"
