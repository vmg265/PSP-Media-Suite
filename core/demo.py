"""A pretend PSP for trying and testing the app without the real thing.

The demo card is an ordinary folder with sample media in it, so syncing,
renaming, backups and everything else really happen. Only its size, and
plugging it in and out, are made up.
"""

import math
import os
import random
import shutil
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageOps

from core import media_manager
from core.config import STATE_DIR
from core.device import Device
from core.transcoder import run_ffmpeg, save_thm, tag_mp3

GB = 1024 ** 3
MODELS = {
    "psp3000": ("PSP-3000", [("PSP-3000", "", 8 * GB)]),
    "go": ("PSP Go, two storages", [("PSP Go", "Internal", int(14.6 * GB)), ("PSP Go M2", "Memory Stick", 4 * GB)]),
}

SONGS = [
    ("Blue Hour in Kyoto", "Mio Arai"), ("Onyx", "Cold Harbour"), ("初恋の駅", "新井ミオ"), ("Ferris", "The Verandas"),
    ("Glass Elevator", "The Verandas"), ("Low Orbit", "Kestrel"), ("Marigold", "Ana Ferreira"), ("Night Drive", "Halcyon Rd."),
    ("Paper Lanterns", "Mio Arai"), ("Save Point", "null pointer"), ("Sunday Static", "Halcyon Rd."),
    ("Terminal Velocity", "Kestrel"), ("Harbour Lights", "Mio Arai"), ("Slow Tide", "Ana Ferreira"),
    ("A Song Title So Long That It Never Fits on One Line of Anything", "Ana Ferreira"),
]
VIDEOS = ["Coast road", "Skate tape 04", "Studio session", "Train window"]
PALETTES = [
    ("#17324d", "#f4a259", "#f6e7cb"), ("#101113", "#e8e6df", "#7d7a72"), ("#f1c6c0", "#b3394c", "#2b1820"),
    ("#0c7c74", "#ffd25e", "#f3f0e4"), ("#d9e4e1", "#2f5d62", "#f28f5b"), ("#20124d", "#ff6f59", "#ffd6a5"),
    ("#f2a900", "#7a2e0e", "#fff3d1"), ("#0b0f2a", "#e4387b", "#37c2d8"), ("#e64a2e", "#fbe6c2", "#5b1a12"),
    ("#1e4d2b", "#c5e063", "#f0f4dc"), ("#c9c3e6", "#40356f", "#f7efe3"), ("#8c1c13", "#f3c98b", "#e9e3d5"),
]


def art(n, size=600):
    """A made-up record sleeve; the same number always gives the same one."""
    ground, ink, extra = PALETTES[n % len(PALETTES)]
    big = 1200  # drawn large and shrunk, for smooth edges
    image = Image.new("RGB", (big, big), ground)
    d = ImageDraw.Draw(image)
    kind, c = n % 6, big // 2
    if kind == 0:  # sun over the sea
        d.ellipse((c - 300, 420, c + 300, 1020), fill=ink)
        for k in range(7):
            d.rectangle((0, 760 + k * 62, big, 772 + k * 66), fill=ground)
        d.rectangle((0, 1090, big, big), fill=extra)
    elif kind == 1:  # ripples
        for k in range(9):
            r = 70 + k * 58
            d.ellipse((c - r, c - r, c + r, c + r), outline=ink if k % 3 else extra, width=16)
    elif kind == 2:  # flower
        for k in range(8):
            x, y = c + 230 * math.cos(k * math.pi / 4), c + 230 * math.sin(k * math.pi / 4)
            d.ellipse((x - 165, y - 165, x + 165, y + 165), fill=ink)
        d.ellipse((c - 130, c - 130, c + 130, c + 130), fill=extra)
    elif kind == 3:  # ferris wheel
        d.ellipse((c - 370, c - 370, c + 370, c + 370), outline=ink, width=52)
        for k in range(8):
            x, y = c + 370 * math.cos(k * math.pi / 4), c + 370 * math.sin(k * math.pi / 4)
            d.line((c, c, x, y), fill=ink, width=22)
            d.ellipse((x - 74, y - 74, x + 74, y + 74), fill=extra)
    elif kind == 4:  # city
        rng = random.Random(n)
        for k in range(7):
            top = rng.randrange(260, 860)
            d.rectangle((90 + k * 150, top, 200 + k * 150, big), fill=ink if k % 2 else extra)
    else:  # planet
        rng = random.Random(n)
        for _ in range(26):
            x, y = rng.randrange(big), rng.randrange(big)
            d.ellipse((x - 7, y - 7, x + 7, y + 7), fill=extra)
        d.ellipse((c - 280, c - 280, c + 280, c + 280), fill=ink)
        d.line((90, c + 190, big - 90, c - 190), fill=extra, width=34)
    return image.resize((size, size), Image.Resampling.LANCZOS)


def _tone(path, seconds, pitch=220):
    run_ffmpeg(["-f", "lavfi", "-i", f"sine={pitch}:d={seconds}", "-af", "volume=0.05", "-ar", "44100", "-ac", "2",
                "-c:a", "libmp3lame", "-b:a", "128k", path])


def _clip(path, seconds, picture, width=480, height=272, fps=25):
    """A video of one still picture, which is quick to make."""
    still = path + ".png"
    ImageOps.fit(picture, (width, height)).save(still)
    run_ffmpeg(["-loop", "1", "-framerate", str(fps), "-t", str(seconds), "-i", still, "-f", "lavfi", "-i",
                f"sine=196:d={seconds}", "-af", "volume=0.05", "-c:v", "libx264", "-preset", "ultrafast",
                "-profile:v", "baseline", "-level", "3.0" if height == 272 else "4.0",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", path])
    os.remove(still)


def _all_at_once(jobs):
    """Run [(function, *arguments)] in parallel, passing on the first error."""
    with ThreadPoolExecutor(4) as pool:
        for job in [pool.submit(*j) for j in jobs]:
            job.result()


class DemoPSP:
    """Creates the demo cards and pretends to plug them in and out."""

    def __init__(self, root=None):
        self.root = root or os.path.join(STATE_DIR, "demo")
        self.model = None       # a key of MODELS while plugged in
        self.nearly_full = False

    def _card(self, name):
        return os.path.join(self.root, "connected", name)

    def _away(self, name):
        return os.path.join(self.root, "unplugged", name)

    def owns(self, path):
        return os.path.abspath(path).startswith(os.path.abspath(self.root) + os.sep)

    def connect(self, model):
        """Plug in a demo PSP, making its card the first time. Takes a few seconds then."""
        self.disconnect()
        for n, (name, _, _) in enumerate(MODELS[model][1]):
            os.makedirs(os.path.join(self.root, "connected"), exist_ok=True)
            if os.path.isdir(self._away(name)):
                os.rename(self._away(name), self._card(name))
            else:
                building = self._card(name) + ".new"  # so a half-made card is never used
                shutil.rmtree(building, ignore_errors=True)
                self._fill(building, few=n > 0)
                os.rename(building, self._card(name))
        self.model = model

    def disconnect(self):
        """Take the card's folder away, just as a pulled cable does, even in the middle of a sync."""
        self.model = None
        connected = os.path.join(self.root, "connected")
        if not os.path.isdir(connected):
            return
        os.makedirs(os.path.join(self.root, "unplugged"), exist_ok=True)
        for name in os.listdir(connected):
            if not name.endswith(".new"):
                shutil.rmtree(self._away(name), ignore_errors=True)
                os.rename(self._card(name), self._away(name))

    def reset(self):
        """Throw the demo cards away; they are made again when next connected."""
        self.disconnect()
        shutil.rmtree(self.root, ignore_errors=True)

    def devices(self):
        found = []
        for name, tag, total in MODELS[self.model][1] if self.model else ():
            path = self._card(name)
            if os.path.isdir(path):
                found.append(Device(path, name, total, self.space(path)[1], tag, demo=True))
        return found

    def space(self, path):
        """(total, free) as the pretend card has it."""
        for model in MODELS.values():
            for name, _, total in model[1]:
                card = self._card(name)
                if os.path.abspath(path) == os.path.abspath(card):
                    if self.nearly_full:
                        return total, 3 * 1024 ** 2
                    used = sum(os.path.getsize(os.path.join(d, f)) for d, _, files in os.walk(card) for f in files)
                    return total, max(0, int(total * 0.36) - used)
        return None

    def _fill(self, card, few):
        for folder in ("MUSIC", "VIDEO", "PICTURE", "PSP/PLAYLIST/MUSIC", "PSP/PLAYLIST/VIDEO", "PSP/SAVEDATA/DEMO00001"):
            os.makedirs(os.path.join(card, *folder.split("/")), exist_ok=True)
        songs, videos = (SONGS[-3:], VIDEOS[:1]) if few else (SONGS, VIDEOS)

        def song(n, title, artist):
            path = os.path.join(card, "MUSIC", f"{title}.mp3")
            _tone(path, 20 + n * 7 % 60, 180 + n * 15)
            tag_mp3(path, title, artist, "Demo songs", None if title == "Save Point" else art(n))

        def video(n, title):
            path = os.path.join(card, "VIDEO", f"{title}.mp4")
            _clip(path, 6, art(n + 7))
            save_thm(art(n + 7), os.path.splitext(path)[0] + ".thm")

        _all_at_once([(song, n, *s) for n, s in enumerate(songs)] + [(video, n, v) for n, v in enumerate(videos)])
        for n in range(2 if few else 8):
            art(n + 3, 960).crop((0, 208, 960, 752)).save(os.path.join(card, "PICTURE", f"Photo {n + 1}.jpg"), quality=88)
        lines = [media_manager.playlist_line(card, "audio", m.path) for m in media_manager.scan_media(card, "audio")]
        media_manager.write_playlist(card, "audio", "Bus ride", lines[:6] + ["\\MUSIC\\A song that was deleted.mp3"])
        if not few:
            media_manager.write_playlist(card, "audio", "Late night", lines[6:10])
        with open(os.path.join(card, "PSP", "SAVEDATA", "DEMO00001", "DATA.BIN"), "wb") as f:
            f.write(bytes(4096))

    def sample_files(self):
        """Files to queue: every kind of media, things that need converting, and one that fails."""
        folder = os.path.join(self.root, "files")
        if not os.path.isdir(folder):
            building = folder + ".new"
            shutil.rmtree(building, ignore_errors=True)
            os.makedirs(building)
            _all_at_once([
                (_tone, os.path.join(building, "Window Seat.mp3"), 45),
                (run_ffmpeg, ["-f", "lavfi", "-i", "sine=262:d=240", "-af", "volume=0.05", os.path.join(building, "Tape Hiss.flac")]),
                (_clip, os.path.join(building, "Garage session (4x3, 60 fps).mp4"), 8, art(4, 1200), 960, 720, 60),
                (_clip, os.path.join(building, "Harbour walk.mp4"), 20, art(0, 1200), 1280, 720, 30),
            ])
            tag_mp3(os.path.join(building, "Window Seat.mp3"), "Window Seat", "Kestrel", "Demo songs", art(16))
            art(5, 1600).save(os.path.join(building, "Beach.png"))
            with open(os.path.join(building, "Damaged file.mp3"), "wb") as f:
                f.write(b"This is not music, so it shows what a failed item looks like.")
            os.rename(building, folder)
        return [os.path.join(folder, n) for n in sorted(os.listdir(folder))]


demo = DemoPSP()
