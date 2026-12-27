"""Copying a PSP's library to the computer and back.

Backups are plain folders with the same layout as the PSP. Files that are
already on the other side are left alone, and nothing is ever deleted.
"""

import os
from dataclasses import dataclass, field

from core.transcoder import Cancelled
from core.transfer import copy_file

SECTIONS = {
    "music": ("Music", ("MUSIC",)),
    "video": ("Videos", ("VIDEO",)),
    "photo": ("Photos", ("PICTURE",)),
    "playlist": ("Playlists", ("PSP", "PLAYLIST")),
    "saves": ("Game saves", ("PSP", "SAVEDATA")),
}


@dataclass
class Plan:
    source: str
    target: str
    files: list = field(default_factory=list)      # [(source path, target path, size)]
    present: int = 0                                # already on the other side
    changed: int = 0                                # of `files`, how many replace an older copy

    @property
    def size(self):
        return sum(size for _, _, size in self.files)


def _find(parent, parts):
    """Resolve folder names ignoring case. Missing parts keep their usual spelling."""
    for part in parts:
        try:
            match = next((n for n in os.listdir(parent) if n.lower() == part.lower()), part)
        except OSError:
            match = part
        parent = os.path.join(parent, match)
    return parent


def _is_newer(ours, theirs):
    """Whether a file is newer, allowing for FAT's 2 s steps and local-time clock shifts."""
    ahead = ours - theirs
    return ahead > 2 and abs(ahead - 3600 * round(ahead / 3600)) > 2


def make_plan(source, target, sections):
    """Compare both sides and list what is missing on the target."""
    plan = Plan(source, target)
    for key in sections:
        parts = SECTIONS[key][1]
        src_root, dst_root = _find(source, parts), _find(target, parts)
        for folder, dirs, names in os.walk(src_root):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name in names:
                if name.startswith(".") or name.endswith(".part"):
                    continue
                src = os.path.join(folder, name)
                dst = os.path.join(dst_root, os.path.relpath(src, src_root))
                try:
                    st = os.stat(src)
                except OSError:
                    continue
                try:
                    other = os.stat(dst)
                except OSError:
                    plan.files.append((src, dst, st.st_size))
                    continue
                resized = st.st_size != other.st_size and st.st_mtime > other.st_mtime - 2
                # Saves keep their size when they change, so their dates matter too.
                edited = key in ("playlist", "saves") and _is_newer(st.st_mtime, other.st_mtime)
                if resized or edited:
                    plan.files.append((src, dst, st.st_size))
                    plan.changed += 1
                else:
                    plan.present += 1
    return plan


def run_plan(plan, on_progress=lambda done, total, name: None, cancelled=lambda: False):
    """Copy everything in the plan. Returns the number of files copied."""
    os.makedirs(plan.target, exist_ok=True)
    total, done = plan.size or 1, 0
    for n, (src, dst, size) in enumerate(plan.files):
        if cancelled():
            raise Cancelled()
        base = done
        name = os.path.basename(src)
        on_progress(base / total, n, name)
        copy_file(src, dst, plan.target, cancelled, lambda p, b=base, s=size: on_progress((b + s * p) / total, n, name))
        done += size
    return len(plan.files)
