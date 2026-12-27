"""Browsing and editing the music, videos, photos and playlists on a PSP."""

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from io import BytesIO

from mutagen.id3 import ID3, TIT2, ID3NoHeaderError
from mutagen.mp3 import MP3
from PIL import Image

from core.config import clean_filename
from core.device import get_media_dir, get_playlist_dir
from core.transcoder import grab_frame, save_thm, tag_mp3

AUDIO_EXTS = (".mp3", ".m4a", ".mp4", ".aa3", ".oma", ".wav", ".wma")
VIDEO_EXTS = (".mp4", ".m4v", ".avi", ".mkv", ".mov")
PHOTO_EXTS = (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff")
EXTS = {"audio": AUDIO_EXTS, "video": VIDEO_EXTS, "photo": PHOTO_EXTS}

# What people can add from the computer; everything is converted on the way.
IMPORT_EXTS = {
    "audio": (".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wav", ".wma"),
    "video": (".mp4", ".m4v", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".flv", ".mpg", ".mpeg", ".ts"),
    "photo": (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp"),
}

PLAYLIST_FOLDERS = {"audio": "MUSIC", "video": "VIDEO"}


def import_kind(path):
    """'audio', 'video', 'photo' or None for a file on the computer."""
    ext = os.path.splitext(path)[1].lower()
    return next((kind for kind, exts in IMPORT_EXTS.items() if ext in exts), None)


@dataclass(frozen=True)
class MediaFile:
    path: str
    name: str          # file name with extension
    kind: str
    size: int
    mtime: float
    folder: str = ""   # sub-folder inside MUSIC/VIDEO/PICTURE, "" for the top level

    @property
    def stem(self):
        return os.path.splitext(self.name)[0]


def scan_media(drive, kind, depth=2):
    """Every media file on the PSP, including the sub-folders the XMB shows as groups."""
    root = get_media_dir(drive, kind)
    found = []

    def walk(folder, relative, levels):
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name.startswith("."):  # includes macOS "._" companions
                        continue
                    try:
                        if entry.is_dir():
                            if levels:
                                walk(entry.path, os.path.join(relative, entry.name), levels - 1)
                        elif entry.name.lower().endswith(EXTS[kind]):
                            st = entry.stat()
                            found.append(MediaFile(entry.path, entry.name, kind, st.st_size, st.st_mtime, relative))
                    except OSError:
                        continue
        except OSError:
            return

    walk(root, "", depth)
    return sorted(found, key=lambda f: f.name.lower())


def read_tags(path):
    """{'title', 'artist', 'album', 'duration'} of an MP3; blanks when unknown."""
    result = {"title": "", "artist": "", "album": "", "duration": 0}
    if not path.lower().endswith(".mp3"):
        return result
    try:
        audio = MP3(path)
    except Exception:  # mutagen raises many types for damaged files
        return result
    result["duration"] = audio.info.length
    for key, frame in (("title", "TIT2"), ("artist", "TPE1"), ("album", "TALB")):
        values = audio.tags.getall(frame) if audio.tags else []
        if values and values[0].text:
            result[key] = str(values[0].text[0])
    return result


def load_cover(path, kind):
    """Album art, video thumbnail, or the photo itself, as a PIL image or None."""
    try:
        if kind == "photo":
            image = Image.open(path)
            image.draft("RGB", (480, 480))  # decode large JPEGs at reduced size
            image.load()
            return image
        if kind == "video":
            thm = _companion_thm(path)
            if thm:
                image = Image.open(thm)
                image.load()
                return image
            return grab_frame(path)
        if path.lower().endswith(".mp3"):
            pictures = ID3(path).getall("APIC")
            if pictures:
                image = Image.open(BytesIO(pictures[0].data))
                image.load()
                return image
    except Exception:  # unreadable art should never take the library down
        pass
    return None


def _companion_thm(video_path):
    base = os.path.splitext(video_path)[0]
    return next((base + ext for ext in (".thm", ".THM") if os.path.isfile(base + ext)), None)


def set_cover(path, kind, image):
    """Replace the album art of an MP3 or the .thm next to a video."""
    if kind == "audio":
        if not path.lower().endswith(".mp3"):
            raise ValueError("Only MP3 files can hold album art.")
        tag_mp3(path, cover=image)
    elif kind == "video":
        save_thm(image, _companion_thm(path) or os.path.splitext(path)[0] + ".thm")
    else:
        raise ValueError("Photos do not have a separate thumbnail.")


def rename_media(drive, media, new_stem):
    """Rename a file along with its thumbnail, title tag and playlist entries.

    Returns the new path. Raises FileExistsError rather than overwriting.
    """
    new_stem = clean_filename(new_stem)
    folder = os.path.dirname(media.path)
    new_name = new_stem + os.path.splitext(media.name)[1]
    new_path = os.path.join(folder, new_name)
    if new_path == media.path:
        return new_path
    if new_path.lower() != media.path.lower() and os.path.exists(new_path):
        raise FileExistsError(f"“{new_name}” already exists.")

    thm = _companion_thm(media.path) if media.kind == "video" else None
    os.rename(media.path, new_path)
    if thm:
        os.replace(thm, os.path.join(folder, new_stem + os.path.splitext(thm)[1]))
    if media.kind == "audio" and new_name.lower().endswith(".mp3"):
        try:
            tags = ID3(new_path)
        except ID3NoHeaderError:
            tags = ID3()
        tags.setall("TIT2", [TIT2(encoding=1, text=new_stem)])
        tags.update_to_v23()
        tags.save(new_path, v2_version=3, v1=2)
    if media.kind in PLAYLIST_FOLDERS:
        _rewrite_playlists(drive, media.kind, {
            playlist_line(drive, media.kind, media.path): playlist_line(drive, media.kind, new_path)
        })
    return new_path


def delete_media(drive, files):
    """Delete files with their thumbnails and take them out of playlists."""
    removed = {}
    try:
        for media in files:
            thm = _companion_thm(media.path) if media.kind == "video" else None
            os.remove(media.path)
            if thm:
                os.remove(thm)
            if media.kind in PLAYLIST_FOLDERS:
                removed.setdefault(media.kind, {})[playlist_line(drive, media.kind, media.path)] = None
    finally:  # keep playlists right even when a later file fails
        for kind, changes in removed.items():
            _rewrite_playlists(drive, kind, changes)


def open_system_folder(folder):
    """Show a folder in the computer's file manager."""
    if sys.platform == "win32":
        os.startfile(folder)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", folder])


# ─── Playlists ────────────────────────────────────────────────────────────────
# The XMB reads UTF-8 .m3u8 files holding absolute paths such as \MUSIC\Song.mp3

def playlist_line(drive, kind, path):
    relative = os.path.relpath(path, get_media_dir(drive, kind))
    return "\\" + PLAYLIST_FOLDERS[kind] + "\\" + relative.replace(os.sep, "\\")


def _normalize_line(line):
    """Compare playlist lines the way FAT does: any slash, any case, no ms0: prefix."""
    line = re.sub(r"^(ms0|ef0):", "", line.strip(), flags=re.IGNORECASE)
    return "\\" + line.replace("/", "\\").lstrip("\\").lower()


def playlist_path(drive, kind, name):
    return os.path.join(get_playlist_dir(drive, kind), name + ".m3u8")


def list_playlists(drive, kind):
    try:
        names = os.listdir(get_playlist_dir(drive, kind))
    except OSError:
        return []
    return sorted((os.path.splitext(n)[0] for n in names
                   if n.lower().endswith(".m3u8") and not n.startswith(".")), key=str.lower)


def read_playlist(drive, kind, name):
    """The playlist's lines, exactly as stored."""
    with open(playlist_path(drive, kind, name), "r", encoding="utf-8-sig", errors="replace") as f:
        return [line.strip() for line in f if line.strip() and not line.startswith("#")]


def write_playlist(drive, kind, name, lines):
    path = playlist_path(drive, kind, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    os.replace(tmp, path)


def create_playlist(drive, kind, name):
    name = clean_filename(name)
    if os.path.exists(playlist_path(drive, kind, name)):
        raise FileExistsError(f"A playlist called “{name}” already exists.")
    write_playlist(drive, kind, name, [])
    return name


def rename_playlist(drive, kind, old, new):
    new = clean_filename(new)
    if new == old:
        return new
    target = playlist_path(drive, kind, new)
    if new.lower() != old.lower() and os.path.exists(target):
        raise FileExistsError(f"A playlist called “{new}” already exists.")
    os.rename(playlist_path(drive, kind, old), target)
    return new


def delete_playlist(drive, kind, name):
    os.remove(playlist_path(drive, kind, name))


def resolve_playlist(drive, kind, name, library):
    """[(line, MediaFile or None)]; None marks a song that is no longer on the PSP."""
    by_line = {_normalize_line(playlist_line(drive, kind, m.path)): m for m in library}
    return [(line, by_line.get(_normalize_line(line))) for line in read_playlist(drive, kind, name)]


def _rewrite_playlists(drive, kind, changes):
    """Replace lines (or drop them, when the new value is None) in every playlist."""
    changes = {_normalize_line(old): new for old, new in changes.items()}
    for name in list_playlists(drive, kind):
        try:
            lines = read_playlist(drive, kind, name)
        except OSError:
            continue
        updated = [changes.get(_normalize_line(line), line) for line in lines]
        updated = [line for line in updated if line is not None]
        if updated != lines:
            write_playlist(drive, kind, name, updated)
