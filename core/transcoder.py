"""FFmpeg conversion to PSP formats, plus covers, thumbnails and tags."""

import json
import os
import shutil
import subprocess
import tempfile
from io import BytesIO

from mutagen.id3 import APIC, ID3, TALB, TIT2, TPE1, ID3NoHeaderError
from mutagen.mp3 import MP3
from PIL import Image, ImageOps

from core.config import get_resource_path

COVER_SIZE = (600, 600)
THM_SIZE = (160, 120)
SCREEN = (480, 272)
MAX_FPS = "30000/1001"

# Video bitrate in kbit/s. "standard" is what v1 always used.
VIDEO_QUALITIES = {
    "compact": ("Compact", 512, 96),
    "standard": ("Standard", 768, 128),
    "high": ("High", 1500, 128),
}
VIDEO_FITS = {
    "fit": "Fit (black bars)",
    "fill": "Fill (crop edges)",
    "stretch": "Stretch",
}
# out_range: phones often record full-range colour, which the PSP would show with the wrong contrast.
_FIT_FILTERS = {
    "fit": "scale=480:272:force_original_aspect_ratio=decrease:force_divisible_by=2:out_range=tv,"
           "pad=480:272:(ow-iw)/2:(oh-ih)/2,setsar=1",
    "fill": "scale=480:272:force_original_aspect_ratio=increase:out_range=tv,crop=480:272,setsar=1",
    "stretch": "scale=480:272:out_range=tv,setsar=1",
}


class Cancelled(Exception):
    """The user stopped the transfer."""


def _find_binary(name):
    exe = f"{name}.exe" if os.name == "nt" else name
    bundled = get_resource_path(exe)
    return bundled if os.path.isfile(bundled) else (shutil.which(name) or bundled)


def get_ffmpeg_path():
    return _find_binary("ffmpeg")


def get_ffprobe_path():
    return _find_binary("ffprobe")


def _no_window():
    """Keep Windows from flashing a console for each FFmpeg run."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def probe(path):
    """ffprobe's description of a file: {'format': {...}, 'streams': [...]}."""
    result = subprocess.run(
        [get_ffprobe_path(), "-v", "error", "-show_format", "-show_streams", "-of", "json", path],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, **_no_window(),
    )
    if result.returncode != 0:
        raise RuntimeError(f"Not a readable media file: {os.path.basename(path)}")
    return json.loads(result.stdout or "{}")


def _duration(info):
    try:
        return float(info.get("format", {}).get("duration") or 0)
    except ValueError:
        return 0.0


def _stream(info, kind):
    return next(
        (s for s in info.get("streams", [])
         if s.get("codec_type") == kind and not s.get("disposition", {}).get("attached_pic")),
        None,
    )


def run_ffmpeg(args, duration=0.0, on_progress=None, cancelled=None):
    """Run FFmpeg, reporting 0..1 progress, and stopping it if cancelled() turns true."""
    cmd = [get_ffmpeg_path(), "-y", "-nostdin", "-v", "error", "-progress", "pipe:1", *args]
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True, **_no_window())
        try:
            for line in proc.stdout:
                if cancelled and cancelled():
                    raise Cancelled()
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and duration and on_progress and value.lstrip("-").isdigit():
                    on_progress(min(1.0, max(0.0, int(value) / 1e6 / duration)))
            proc.wait()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            proc.stdout.close()
        if proc.returncode != 0:
            err.seek(0)
            lines = err.read().decode("utf-8", "replace").strip().splitlines()
            raise RuntimeError(f"Conversion failed: {lines[-1] if lines else 'unknown FFmpeg error'}")


# ── Audio ──

def is_psp_ready_audio(info):
    """MP3s in this range play on the PSP as they are, so re-encoding only loses quality."""
    audio = _stream(info, "audio")
    return bool(audio) and audio.get("codec_name") == "mp3" and audio.get("sample_rate") in ("44100", "48000") \
        and "mp3" in info.get("format", {}).get("format_name", "")


def convert_audio(src, out_mp3, bitrate=192, on_progress=None, cancelled=None):
    """Make a PSP-ready MP3. Returns True when the source was copied without re-encoding."""
    info = probe(src)
    if not _stream(info, "audio"):
        raise RuntimeError("This file has no audio in it.")
    if is_psp_ready_audio(info):
        shutil.copyfile(src, out_mp3)
        return True
    run_ffmpeg(
        ["-i", src, "-vn", "-map", "0:a:0", "-ar", "44100", "-ac", "2", "-c:a", "libmp3lame",
         "-b:a", f"{bitrate}k", "-id3v2_version", "3", out_mp3],
        _duration(info), on_progress, cancelled,
    )
    return False


def tag_mp3(path, title=None, artist=None, album=None, cover=None, overwrite=True):
    """Write ID3v2.3 tags (the version the PSP reads).

    With overwrite=False only missing fields are filled in, which keeps the
    artist, album and cover of music the user already had.
    """
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        tags = ID3()
    for frame, value in ((TIT2, title), (TPE1, artist), (TALB, album)):
        if value and (overwrite or not tags.getall(frame.__name__)):
            tags.setall(frame.__name__, [frame(encoding=1, text=value)])
    if cover is not None and (overwrite or not tags.getall("APIC")):
        tags.delall("APIC")
        tags.add(APIC(encoding=0, mime="image/jpeg", type=3, desc="Cover", data=cover_jpeg(cover)))
    tags.update_to_v23()
    tags.save(path, v2_version=3, v1=2)


# ── Video ──

def _fps(stream):
    try:
        num, den = (stream.get("avg_frame_rate") or "0/1").split("/")
        return float(num) / float(den)
    except (ValueError, ZeroDivisionError):
        return 0.0


def is_psp_ready_video(info):
    video, audio = _stream(info, "video"), _stream(info, "audio")
    return bool(video) and "mp4" in info.get("format", {}).get("format_name", "") \
        and video.get("codec_name") == "h264" and "Baseline" in video.get("profile", "") \
        and video.get("pix_fmt") == "yuv420p" and 0 < video.get("level", 99) <= 30 \
        and (video.get("width"), video.get("height")) == SCREEN and 0 < _fps(video) <= 30 \
        and (audio is None or (audio.get("codec_name") == "aac" and audio.get("channels", 9) <= 2))


def convert_video(src, out_mp4, quality="standard", fit="fit", on_progress=None, cancelled=None):
    """Make a PSP-ready MP4: H.264 Baseline 3.0, 480x272, at most 29.97 fps, AAC stereo."""
    info = probe(src)
    if not _stream(info, "video"):
        raise RuntimeError("This file has no video in it.")
    if is_psp_ready_video(info):
        shutil.copyfile(src, out_mp4)
        return True
    _, video_kbps, audio_kbps = VIDEO_QUALITIES.get(quality, VIDEO_QUALITIES["standard"])
    run_ffmpeg(
        ["-i", src, "-map", "0:v:0", "-map", "0:a:0?",
         "-c:v", "libx264", "-profile:v", "baseline", "-level", "3.0", "-pix_fmt", "yuv420p", "-color_range", "tv",
         "-vf", _FIT_FILTERS.get(fit, _FIT_FILTERS["fit"]), "-fpsmax", MAX_FPS,
         "-b:v", f"{video_kbps}k", "-maxrate", f"{video_kbps * 2}k", "-bufsize", f"{video_kbps * 4}k",
         "-c:a", "aac", "-ac", "2", "-b:a", f"{audio_kbps}k", "-ar", "48000",
         "-movflags", "+faststart", out_mp4],
        _duration(info), on_progress, cancelled,
    )
    return False


def grab_frame(video_path, timeout=20):
    """A still from the video as a PIL image, or None."""
    for at in ("5", "0"):  # short clips have nothing at 5 s
        try:
            out = subprocess.run(
                [get_ffmpeg_path(), "-nostdin", "-v", "error", "-ss", at, "-i", video_path,
                 "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"],
                capture_output=True, timeout=timeout, **_no_window(),
            ).stdout
            if out:
                image = Image.open(BytesIO(out))
                image.load()
                return image
        except (OSError, subprocess.SubprocessError):
            return None
    return None


# ── Images ──

def cover_jpeg(image):
    """A square 600x600 JPEG for album art, cropped from the centre."""
    buf = BytesIO()
    ImageOps.fit(image.convert("RGB"), COVER_SIZE, Image.Resampling.LANCZOS).save(buf, "JPEG", quality=85)
    return buf.getvalue()


def save_thm(image, path):
    """The 160x120 JPEG the PSP shows next to a video."""
    ImageOps.fit(image.convert("RGB"), THM_SIZE, Image.Resampling.LANCZOS).save(path, "JPEG", quality=90)


def convert_photo(src, out_jpg, max_size=(960, 544)):
    """A baseline JPEG small enough for the PSP photo viewer, the right way up."""
    with Image.open(src) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        if image.height > image.width:
            max_size = max_size[::-1]
        image.thumbnail(max_size, Image.Resampling.LANCZOS)
        image.save(out_jpg, "JPEG", quality=88, progressive=False)


def read_duration_mp3(path):
    try:
        return MP3(path).info.length
    except Exception:  # mutagen raises many types for damaged files
        return 0
