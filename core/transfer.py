"""The transfer queue: download, convert, tag and copy media onto the PSP.

Nothing here knows about the UI. The engine reports through callbacks, which
may arrive on any thread.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback
import uuid
from dataclasses import asdict, dataclass, field

from core import downloader
from core.config import LOG_PATH, QUEUE_PATH, clean_filename, format_size
from core.device import get_media_dir
from core.media_manager import playlist_line, write_playlist
from core.transcoder import (
    Cancelled, convert_audio, convert_photo, convert_video, grab_frame, save_thm, tag_mp3,
)

QUEUED, WORKING, DONE, SKIPPED, FAILED = "queued", "working", "done", "skipped", "failed"
FAT32_MAX = 4 * 1024 ** 3 - 1
SPACE_MARGIN = 4 * 1024 ** 2


@dataclass
class TransferItem:
    kind: str                 # audio | video | photo
    title: str
    source: str               # a web address, or a file path when is_local
    is_local: bool = False
    is_playlist: bool = False
    artist: str = ""
    duration: float = 0
    thumb: str = ""
    count: int = 0            # items in the playlist, when known
    quality: str = ""         # video only; "" means the default from Settings
    fit: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    # Live state
    status: str = QUEUED
    stage: str = ""
    progress: float = 0.0
    error: str = ""

    @property
    def finished(self):
        return self.status in (DONE, SKIPPED)


def item_from_entry(entry, kind):
    """Queue item for a search result from core.downloader."""
    return TransferItem(
        kind=kind, title=entry["title"], source=entry["url"], artist=entry["artist"],
        duration=entry["duration"], thumb=entry["thumb"], is_playlist=entry["is_playlist"], count=entry["count"],
    )


def item_from_file(path, kind):
    title = os.path.splitext(os.path.basename(path))[0]
    return TransferItem(kind=kind, title=title, source=path, is_local=True)


def output_name(title, kind):
    return clean_filename(title) + {"audio": ".mp3", "video": ".mp4", "photo": ".jpg"}[kind]


class _AlreadyThere(Exception):
    """The PSP already has this file, and the user wants to keep it."""


# ── Making the PSP files (also used by the wireless server) ──

def make_audio(work_dir, *, url=None, path=None, title, artist="", album="", thumb="",
               bitrate=192, browser=None, on_progress=lambda stage, p: None, cancelled=lambda: False):
    """Produce a tagged MP3 in work_dir and return its path."""
    info = None
    if url:
        def downloading(p):
            if cancelled():
                raise Cancelled()
            on_progress("Downloading", p)
        path, info = downloader.download(url, work_dir, "audio", browser, downloading)
    out = os.path.join(work_dir, "out.mp3")
    on_progress("Converting", 0)
    convert_audio(path, out, bitrate, lambda p: on_progress("Converting", p), cancelled)
    if url:
        tag_mp3(out, title, (info or {}).get("artist") or artist or "YouTube", album or "PSP Media Suite",
                downloader.get_best_thumbnail(info, thumb))
    else:
        # Music the user already had keeps its own tags and art.
        tag_mp3(out, title, artist or None, None, grab_frame(path), overwrite=False)
    return out


def make_video(work_dir, *, url=None, path=None, thumb="", quality="standard", fit="fit",
               browser=None, on_progress=lambda stage, p: None, cancelled=lambda: False):
    """Produce an MP4 (and .thm when possible). Returns (mp4, thm or None)."""
    info = None
    if url:
        def downloading(p):
            if cancelled():
                raise Cancelled()
            on_progress("Downloading", p)
        path, info = downloader.download(url, work_dir, "video", browser, downloading)
    out = os.path.join(work_dir, "out.mp4")
    on_progress("Converting", 0)
    convert_video(path, out, quality, fit, lambda p: on_progress("Converting", p), cancelled)
    image = downloader.get_best_thumbnail(info, thumb) if url else None
    image = image or grab_frame(out)
    thm = None
    if image:
        thm = os.path.join(work_dir, "out.thm")
        save_thm(image, thm)
    return out, thm


class TransferEngine:
    """A queue of TransferItems worked through by a few threads."""

    def __init__(self, settings, on_change=None, on_finished=None, on_log=None, queue_path=QUEUE_PATH):
        self.settings = settings
        self.items = []
        self.on_change = on_change or (lambda item: None)      # None: the list itself changed
        self.on_finished = on_finished or (lambda summary: None)
        self.on_log = on_log or (lambda message: None)
        self.queue_path = queue_path
        self.drive = None
        self._lock = threading.RLock()
        self._copy_lock = threading.Lock()   # USB storage is fastest one file at a time
        self._workers = 0
        self._stop = threading.Event()
        self._removed = set()
        self._claimed = {}                   # output path -> item id, for this run
        self._run = {}

    # ── The queue ──

    @property
    def running(self):
        return self._workers > 0

    def add(self, items):
        """Add items, ignoring ones already waiting. Returns how many were added."""
        added = 0
        with self._lock:
            waiting = {(i.source, i.kind) for i in self.items if not i.finished}
            for item in items:
                if (item.source, item.kind) not in waiting:
                    waiting.add((item.source, item.kind))
                    self.items.append(item)
                    added += 1
        self._queue_changed()
        return added

    def remove(self, item_id):
        """Take an item out; if it is being worked on, that work stops."""
        with self._lock:
            self._removed.add(item_id)
            self.items = [i for i in self.items if i.id != item_id]
        self._queue_changed()

    def clear(self, finished_only=False):
        with self._lock:
            keep = [i for i in self.items if i.status == WORKING or (finished_only and not i.finished)]
            self.items = keep
        self._queue_changed()

    def move(self, item_id, new_index):
        with self._lock:
            item = next((i for i in self.items if i.id == item_id), None)
            if item:
                self.items.remove(item)
                self.items.insert(new_index, item)
        self._queue_changed()

    def retry(self, item_id=None):
        """Put failed items (or one of them) back in line."""
        with self._lock:
            for item in self.items:
                if item.status == FAILED and item_id in (None, item.id):
                    self._reset(item)
        self._queue_changed()

    @staticmethod
    def _reset(item):
        item.status, item.stage, item.progress, item.error = QUEUED, "", 0.0, ""

    def pending(self):
        with self._lock:
            return [i for i in self.items if i.status == QUEUED]

    def overall_progress(self):
        with self._lock:
            if not self.items:
                return 0.0
            return sum(1.0 if i.finished or i.status == FAILED else i.progress for i in self.items) / len(self.items)

    def _queue_changed(self):
        self.save()
        self.on_change(None)

    def save(self):
        """Remember unfinished items so closing the app does not lose the queue."""
        with self._lock:
            data = [asdict(i) for i in self.items if not i.finished]
        try:
            os.makedirs(os.path.dirname(self.queue_path), exist_ok=True)
            tmp = f"{self.queue_path}.{threading.get_ident()}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, self.queue_path)
        except OSError as e:
            self.on_log(f"Could not save the queue: {e}")

    def restore(self):
        try:
            with open(self.queue_path, "r", encoding="utf-8") as f:
                items = [TransferItem(**data) for data in json.load(f)]
        except (OSError, ValueError, TypeError):
            return
        for item in items:
            self._reset(item)
        with self._lock:
            self.items = items + self.items
        self.on_change(None)

    # ── Running ──

    def start(self, drive):
        """Begin copying to `drive`. Items added while running are picked up too."""
        with self._lock:
            if self.running or not self.pending():
                return False
            self.drive = drive
            self._stop.clear()
            self._removed.clear()
            self._claimed.clear()
            self._run = {DONE: 0, SKIPPED: 0, FAILED: 0}
            self._workers = max(1, min(4, self.settings.parallel_jobs))
            workers = self._workers
        for n in range(workers):
            threading.Thread(target=self._work, name=f"transfer-{n}", daemon=True).start()
        self.on_change(None)
        return True

    def stop(self):
        """Stop after abandoning the current items, which go back in the queue."""
        self._stop.set()

    def _next(self):
        """The next item to work on; or, when there is none, whether this was the last worker."""
        with self._lock:
            if not self._stop.is_set():
                for item in self.items:
                    if item.status == QUEUED:
                        item.status, item.stage = WORKING, "Starting"
                        return item
            # Leaving under the lock means an item can never be added unnoticed
            # between this check and the engine counting as stopped.
            self._workers -= 1
            return self._workers == 0

    def _work(self):
        while True:
            item = self._next()
            if isinstance(item, bool):
                if item:  # exactly one worker is the last to leave
                    self._finish()
                return
            self.on_change(item)
            self._process(item)
            self._queue_changed()

    def _finish(self):
        if sys.platform == "darwin":  # remove the "._" files macOS leaves behind
            subprocess.run(["dot_clean", "-m", self.drive], capture_output=True)
        self.on_change(None)
        self.on_finished({**self._run, "stopped": self._stop.is_set()})

    def _process(self, item):
        def cancelled():
            return self._stop.is_set() or item.id in self._removed

        try:
            with tempfile.TemporaryDirectory(prefix="pspms-") as work_dir:
                if item.is_playlist:
                    status = self._process_playlist(item, work_dir, cancelled)
                else:
                    self._process_one(item, work_dir, cancelled, self._reporter(item))
                    status = DONE
            item.status, item.stage, item.progress = status, "", 1.0
            self.on_log(f"Copied: {item.title}")
        except _AlreadyThere:
            item.status, item.stage, item.progress = SKIPPED, "", 1.0
            self.on_log(f"Already on the PSP: {item.title}")
        except Exception as e:
            if cancelled():  # yt-dlp wraps our Cancelled in its own error
                self._reset(item)
                return
            item.status, item.stage, item.error = FAILED, "", downloader.friendly_error(e)
            self.on_log(f"Failed: {item.title}: {item.error}")
            self._write_traceback(item)
        with self._lock:
            self._run[item.status] += 1

    def _reporter(self, item, start=0.0, span=1.0, prefix=""):
        """Map one item's stages onto a single 0..1 bar."""
        weights = {"Downloading": (0.0, 0.5), "Converting": (0.5, 0.4), "Copying": (0.9, 0.1)}
        if item.is_local:
            weights = {"Converting": (0.0, 0.85), "Copying": (0.85, 0.15)}
        last = [None, -1.0]

        def report(stage, p):
            offset, weight = weights[stage]
            progress = start + span * (offset + weight * p)
            item.stage = f"{prefix}{stage}"
            item.progress = progress
            if stage != last[0] or abs(progress - last[1]) >= 0.01:
                last[0], last[1] = stage, progress
                self.on_change(item)
        return report

    def _process_one(self, item, work_dir, cancelled, report, title=None, source=None, artist=None,
                     thumb=None, album=""):
        """Convert and copy one song, video or photo. Returns its path on the PSP."""
        title, source = title or item.title, source or item.source
        s = self.settings
        folder = get_media_dir(self.drive, item.kind)
        target = self._claim(os.path.join(folder, output_name(title, item.kind)), source)
        where = {"path": source} if item.is_local else {"url": source}
        if item.is_local and not os.path.isfile(source):
            raise FileNotFoundError("The original file is no longer there.")

        extra = None
        if item.kind == "audio":
            made = make_audio(work_dir, **where, title=title, artist=artist or item.artist, album=album,
                              thumb=thumb or item.thumb, bitrate=s.audio_bitrate, browser=s.browser,
                              on_progress=report, cancelled=cancelled)
        elif item.kind == "video":
            made, extra = make_video(work_dir, **where, thumb=thumb or item.thumb,
                                     quality=item.quality or s.video_quality, fit=item.fit or s.video_fit,
                                     browser=s.browser, on_progress=report, cancelled=cancelled)
        else:
            made = os.path.join(work_dir, "out.jpg")
            report("Converting", 0)
            convert_photo(source, made)

        with self._copy_lock:
            if extra:
                self._copy(extra, os.path.splitext(target)[0] + ".thm", cancelled)
            self._copy(made, target, cancelled, lambda p: report("Copying", p))
        return target

    def _process_playlist(self, item, work_dir, cancelled):
        report = self._reporter(item)
        item.stage = "Reading playlist"
        self.on_change(item)
        _, entries = downloader.fetch_playlist(item.source, self.settings.browser)
        if not entries:
            raise RuntimeError("This playlist is empty or private.")
        item.count = len(entries)
        lines, errors = [], []
        for n, entry in enumerate(entries):
            if cancelled():
                raise Cancelled()
            report = self._reporter(item, n / len(entries), 1 / len(entries), f"{n + 1} of {len(entries)}: ")
            song_dir = os.path.join(work_dir, str(n))
            os.makedirs(song_dir)
            try:
                target = self._process_one(item, song_dir, cancelled, report, entry["title"], entry["url"],
                                           entry["artist"], entry["thumb"], album=item.title)
                lines.append(playlist_line(self.drive, item.kind, target))
            except _AlreadyThere as there:
                lines.append(playlist_line(self.drive, item.kind, str(there)))
            except Exception as e:
                if cancelled() or not os.path.isdir(self.drive):
                    raise
                errors.append(entry["title"])
                self.on_log(f"Failed: {entry['title']}: {downloader.friendly_error(e)}")
            finally:
                shutil.rmtree(song_dir, ignore_errors=True)
        if lines:
            write_playlist(self.drive, item.kind, clean_filename(item.title), lines)
        if errors:
            raise RuntimeError(f"{len(errors)} of {len(entries)} could not be copied. Retry to fetch the rest.")
        return DONE

    def _claim(self, target, source):
        """Decide the final file name, following the user's choice for existing files."""
        with self._lock:
            owner = self._claimed.get(target.lower())
            exists = os.path.exists(target)
            # Two different items with the same title must not overwrite each other.
            clash = owner is not None and owner != source
            if exists and not clash and owner is None and self.settings.on_conflict == "skip":
                raise _AlreadyThere(target)
            if clash or (exists and self.settings.on_conflict == "keep_both"):
                base, ext = os.path.splitext(target)
                n = 2
                while os.path.exists(f"{base} ({n}){ext}") or f"{base} ({n}){ext}".lower() in self._claimed:
                    n += 1
                target = f"{base} ({n}){ext}"
            self._claimed[target.lower()] = source
            return target

    def _copy(self, src, dst, cancelled=lambda: False, on_progress=lambda p: None):
        copy_file(src, dst, self.drive, cancelled, on_progress)

    def _write_traceback(self, item):
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(f"\n--- {item.title} ---\n{traceback.format_exc()}\n")
        except OSError:
            pass


def free_space(drive):
    from core.demo import demo  # imported late: the demo card is itself made with core tools
    pretend = demo.space(drive) if demo.owns(drive) else None
    return pretend[1] if pretend else shutil.disk_usage(drive).free


def copy_file(src, dst, drive, cancelled=lambda: False, on_progress=lambda p: None):
    """Copy so that a pulled cable never leaves a half-written file under the real name."""
    if not os.path.isdir(drive):
        raise OSError("The PSP was disconnected during the transfer.")
    size = os.path.getsize(src)
    if size > FAT32_MAX:
        raise OSError("This file is over 4 GB, the largest size a Memory Stick can hold.")
    if free_space(drive) < size + SPACE_MARGIN:
        raise OSError(f"Not enough space on the PSP. This file needs {format_size(size)}.")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    part = dst + ".part"
    try:
        with open(src, "rb") as fin, open(part, "wb") as fout:
            done = 0
            while chunk := fin.read(1024 * 1024):
                if cancelled():
                    raise Cancelled()
                fout.write(chunk)
                done += len(chunk)
                on_progress(done / size)
            fout.flush()
            os.fsync(fout.fileno())
        try:
            st = os.stat(src)
            os.utime(part, (st.st_atime, st.st_mtime))
        except OSError:
            pass  # some shared drives refuse this; the copy itself is fine
        os.replace(part, dst)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
