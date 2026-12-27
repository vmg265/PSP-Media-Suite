"""Finding connected PSPs and the standard folders on them."""

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class Device:
    """A PSP, memory card, or folder that media can be copied to."""
    path: str
    name: str
    total: int = 0
    free: int = 0
    tag: str = ""        # "Internal" / "Memory Stick" when a PSP Go shows both
    custom: bool = False
    demo: bool = False   # the pretend PSP from developer mode

    @property
    def used(self):
        return max(0, self.total - self.free)

    @property
    def label(self):
        return f"{self.name} ({self.tag})" if self.tag else self.name


def _is_psp_folder(path, is_removable_media=False):
    """
    Checks if a directory appears to be a PSP drive / volume.
    - If is_removable_media is True (e.g. ChromeOS /mnt/chromeos/removable/*),
      the user explicitly plugged in and shared this USB drive, so even an empty
      or freshly formatted drive qualifies.
    - Otherwise, looks case-insensitively for PSP directory markers:
      PSP, MUSIC, VIDEO, ISO, MP_ROOT, PICTURE, SEPLUGINS, ROMS, RETROSHELL,
      or having 'PSP' in the volume/directory name.
    """
    if not os.path.isdir(path):
        return False

    # Drives explicitly shared from ChromeOS removable storage are always candidates
    if is_removable_media:
        return True

    base_name = os.path.basename(path).upper()
    if "PSP" in base_name:
        return True

    try:
        entries = {e.upper() for e in os.listdir(path)}
        if "PSP" in entries:
            return True
        if "MUSIC" in entries and "VIDEO" in entries:
            return True
        if bool(entries & {"ISO", "MP_ROOT", "SEPLUGINS", "RETROSHELL", "ROMS"}):
            return True
    except Exception:
        pass

    return False


def _find_psp_paths():
    """
    Scans system partitions and common removable storage locations for PSP drives
    (including multi-LUN devices like PSP Go with both Internal Storage and Memory Stick M2).
    """
    candidate_paths = []
    seen_paths = set()

    def add_candidate(path, is_removable_media=False):
        try:
            real_p = os.path.realpath(path)
            if real_p in seen_paths or not os.path.isdir(path):
                return
            if _is_psp_folder(path, is_removable_media=is_removable_media):
                seen_paths.add(real_p)
                candidate_paths.append((path, is_removable_media))
        except Exception:
            pass

    # 1. ChromeOS Removable & External Mounts (seneschal 9p shares)
    for cros_base in ["/mnt/chromeos/removable", "/mnt/external"]:
        if os.path.exists(cros_base):
            try:
                for item in sorted(os.listdir(cros_base)):
                    p = os.path.join(cros_base, item)
                    if os.path.isdir(p):
                        add_candidate(p, is_removable_media=True)
            except Exception:
                pass

    # 2. Linux Media Mounts (/media/*, /run/media/*, and nested user directories)
    for media_base in ["/media", "/run/media"]:
        if os.path.exists(media_base):
            try:
                for item in sorted(os.listdir(media_base)):
                    sub = os.path.join(media_base, item)
                    if os.path.isdir(sub):
                        add_candidate(sub, is_removable_media=False)
                        try:
                            for nested in sorted(os.listdir(sub)):
                                nested_p = os.path.join(sub, nested)
                                if os.path.isdir(nested_p):
                                    add_candidate(nested_p, is_removable_media=False)
                        except Exception:
                            pass
            except Exception:
                pass

    # 3. macOS Mounts (/Volumes/*)
    if os.path.exists("/Volumes"):
        try:
            for item in sorted(os.listdir("/Volumes")):
                p = os.path.join("/Volumes", item)
                if os.path.isdir(p) and not item.startswith("."):
                    add_candidate(p, is_removable_media=False)
        except Exception:
            pass

    # 4. Mounted partitions via psutil (Windows drive letters & Linux mountpoints)
    system_skips = {
        "/", "/dev", "/proc", "/sys", "/etc", "/var", "/tmp", "/boot",
        "/usr", "/run", "/opt", "/dev/shm", "/run/lock", "/sys/fs/cgroup",
        "/mnt/chromeos", "/mnt/chromeos/fonts", "/mnt/chromeos/MyFiles"
    }
    try:
        for part in psutil.disk_partitions(all=True):
            mp = part.mountpoint
            if mp in system_skips or mp.startswith(("/proc", "/sys", "/dev")):
                continue
            add_candidate(mp, is_removable_media=False)
    except Exception:
        pass

    return [path for path, _ in candidate_paths]


def _describe(path, custom=False):
    clean = path.rstrip("/\\")
    name = os.path.basename(clean) or clean or path
    try:
        total, _, free = shutil.disk_usage(path)
    except OSError:
        total = free = 0
    return Device(path=path, name=name, total=total, free=free, custom=custom)


def _storage_tag(device, others):
    """Tell a PSP Go's 16 GB internal storage apart from its M2 card."""
    def is_go_internal(d):
        return 14.2 <= d.total / 1024 ** 3 <= 15.2

    name = device.name.lower()
    if "internal" in name or "ef0" in name:
        return "Internal"
    if "m2" in name or "ms0" in name or "memory" in name:
        return "Memory Stick"
    if is_go_internal(device) and not any(is_go_internal(o) for o in others):
        return "Internal"
    if not is_go_internal(device) and any(is_go_internal(o) for o in others):
        return "Memory Stick"
    return ""


def list_devices(custom_folders=()):
    """All connected PSP storages, followed by any folders the user added by hand."""
    found = [_describe(p) for p in _find_psp_paths()]
    known = {os.path.realpath(d.path) for d in found}
    if len(found) > 1:
        found = [
            Device(d.path, d.name, d.total, d.free, _storage_tag(d, [o for o in found if o is not d]))
            for d in found
        ]
    for folder in custom_folders:
        if os.path.isdir(folder) and os.path.realpath(folder) not in known:
            known.add(os.path.realpath(folder))
            found.append(_describe(folder, custom=True))
    return found


def _existing_dir(parent, name):
    """`parent/name`, matching the case already on disk (exFAT/ext4 readers vary)."""
    if not parent:
        return ""
    for candidate in (name, name.lower(), name.capitalize()):
        path = os.path.join(parent, candidate)
        if os.path.isdir(path):
            return path
    return os.path.join(parent, name)


def get_music_dir(drive_path):
    return _existing_dir(drive_path, "MUSIC")


def get_video_dir(drive_path):
    return _existing_dir(drive_path, "VIDEO")


def get_photo_dir(drive_path):
    return _existing_dir(drive_path, "PICTURE")


def get_media_dir(drive_path, media_type):
    return {"audio": get_music_dir, "video": get_video_dir, "photo": get_photo_dir}[media_type](drive_path)


def get_playlist_dir(drive_path, media_type="audio"):
    """The PSP/PLAYLIST folder for music or video playlists."""
    if not drive_path:
        return ""
    base = _existing_dir(_existing_dir(drive_path, "PSP"), "PLAYLIST")
    return _existing_dir(base, "MUSIC" if media_type == "audio" else "VIDEO")


def eject_device(path):
    """Flush and unmount a drive so the PSP can be unplugged. Raises on failure."""
    if sys.platform == "win32":
        drive = os.path.splitdrive(path)[0]
        script = (
            "$s = New-Object -ComObject Shell.Application; "
            f"$s.Namespace(17).ParseName('{drive}').InvokeVerb('Eject')"
        )
        cmd = ["powershell", "-NoProfile", "-Command", script]
        flags = subprocess.CREATE_NO_WINDOW
    elif sys.platform == "darwin":
        cmd, flags = ["diskutil", "eject", path], 0
    else:
        os.sync()
        source = next((p.device for p in psutil.disk_partitions(all=True) if p.mountpoint == path), None)
        if not source:
            raise RuntimeError("This folder is not a separate drive, so there is nothing to eject.")
        cmd = ["udisksctl", "unmount", "-b", source] if shutil.which("udisksctl") else ["umount", path]
        flags = 0
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60, creationflags=flags)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "The drive is still in use.")
