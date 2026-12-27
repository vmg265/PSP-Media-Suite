"""YouTube search and downloads through yt-dlp."""

import os
from io import BytesIO

import requests
import yt_dlp
from PIL import Image

from core.config import get_resource_path

# The PSP screen is 272 lines tall, so anything above 480p is only extra waiting.
VIDEO_FORMAT = (
    "bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480]/"
    "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best"
)
AUDIO_FORMAT = "bestaudio/best"


class _QuietLogger:
    """yt-dlp errors are raised as well, so printing them would only repeat them."""

    def debug(self, msg):
        pass

    info = warning = error = debug


def get_js_runtimes():
    """Points yt-dlp at the bundled Deno binary, falling back to one on the system PATH."""
    deno = get_resource_path("deno.exe" if os.name == 'nt' else "deno")
    return {'deno': {'path': deno} if os.path.isfile(deno) else {}}


def get_ydl_opts(browser=None, **extra_opts):
    """Standard yt-dlp options, with optional browser cookies.

    The YouTube player client is deliberately not set: YouTube regularly starts
    rejecting individual clients with HTTP 403, and yt-dlp updates its defaults to match.
    """
    opts = {
        'quiet': True,
        'no_warnings': True,
        'noprogress': True,
        'logger': _QuietLogger(),
        'js_runtimes': get_js_runtimes(),
        'retries': 5,
        'fragment_retries': 5,
        'socket_timeout': 20,
    }
    if browser and browser != "None":
        opts['cookiesfrombrowser'] = (browser.lower(),)
    opts.update(extra_opts)
    return opts


def is_url(text):
    return text.strip().lower().startswith(("http://", "https://"))


def _entry_url(entry):
    url = entry.get('webpage_url') or entry.get('url') or ""
    if url.startswith("http"):
        return url
    vid = str(entry.get('id') or url)
    if entry.get('_type') == 'playlist' or vid.startswith(('PL', 'OL', 'RD')):
        return f"https://www.youtube.com/playlist?list={vid}"
    return f"https://www.youtube.com/watch?v={vid}" if vid else ""


def _thumb_url(entry, wanted_width=320):
    """The smallest thumbnail that still looks sharp in a list."""
    thumbs = [t for t in entry.get('thumbnails') or [] if t.get('url')]
    if not thumbs:
        return entry.get('thumbnail') or ""
    big_enough = [t for t in thumbs if (t.get('width') or 0) >= wanted_width]
    return min(big_enough, key=lambda t: t['width'])['url'] if big_enough else thumbs[-1]['url']


def normalize_entry(entry):
    """Reduce a yt-dlp entry to the fields the app uses."""
    url = _entry_url(entry)
    is_playlist = entry.get('_type') == 'playlist' or 'entries' in entry or 'playlist?list=' in url
    return {
        'url': url,
        'title': entry.get('title') or "Untitled",
        'artist': entry.get('artist') or entry.get('channel') or entry.get('uploader') or "",
        'duration': entry.get('duration') or 0,
        'thumb': _thumb_url(entry),
        'is_playlist': is_playlist,
        'count': entry.get('playlist_count') or 0,
    }


def _entries(info):
    # Deleted and private videos come through as None or without a duration and title.
    return [normalize_entry(e) for e in (info.get('entries') or [])
            if e and e.get('title') not in ('[Private video]', '[Deleted video]')]


def fetch_playlist(url, browser=None):
    """(playlist, [entries]) for a playlist link."""
    with yt_dlp.YoutubeDL(get_ydl_opts(browser, extract_flat=True)) as ydl:
        info = ydl.extract_info(url, download=False) or {}
    entries = _entries(info)
    playlist = normalize_entry({**info, '_type': 'playlist'})
    playlist['url'] = url
    playlist['count'] = len(entries)
    playlist['thumb'] = playlist['thumb'] or next((e['thumb'] for e in entries if e['thumb']), "")
    return playlist, entries


def search(query, browser=None, limit=24):
    """Search YouTube, or look up a pasted link.

    Returns {'playlist': dict or None, 'entries': [...], 'more': bool}.
    """
    query = query.strip()
    if is_url(query):
        if "list=" in query or "/playlist" in query or "/album" in query:
            playlist, entries = fetch_playlist(query, browser)
            if entries:
                return {'playlist': playlist, 'entries': entries, 'more': False}
        with yt_dlp.YoutubeDL(get_ydl_opts(browser, extract_flat=True, noplaylist=True)) as ydl:
            info = ydl.extract_info(query, download=False) or {}
        if info.get('entries') is not None:
            return {'playlist': normalize_entry({**info, '_type': 'playlist'}), 'entries': _entries(info), 'more': False}
        return {'playlist': None, 'entries': [normalize_entry(info)] if info else [], 'more': False}

    with yt_dlp.YoutubeDL(get_ydl_opts(browser, extract_flat=True)) as ydl:
        info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False) or {}
    raw = [e for e in info.get('entries') or [] if e]
    return {'playlist': None, 'entries': _entries(info), 'more': len(raw) >= limit}


def download(url, folder, kind, browser=None, on_progress=None):
    """Download one item into `folder`. Returns (file path, yt-dlp info)."""
    def hook(status):
        if not on_progress:
            return
        total = status.get('total_bytes') or status.get('total_bytes_estimate')
        if status.get('status') == 'downloading':
            on_progress(min(1.0, (status.get('downloaded_bytes') or 0) / total) if total else 0.0)

    from core.transcoder import get_ffmpeg_path
    opts = get_ydl_opts(
        browser,
        format=AUDIO_FORMAT if kind == 'audio' else VIDEO_FORMAT,
        outtmpl=os.path.join(folder, "source.%(ext)s"),
        ffmpeg_location=get_ffmpeg_path(),
        noplaylist=True,
        progress_hooks=[hook],
    )
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
    files = [os.path.join(folder, f) for f in os.listdir(folder) if f.startswith("source.")]
    if not files:
        raise RuntimeError("YouTube did not return a file for this item.")
    return max(files, key=os.path.getsize), info


def fetch_image(url, timeout=8):
    """Download an image as a PIL image, or None."""
    if not url or not url.startswith("http"):
        return None
    try:
        r = requests.get(url, timeout=timeout)
        r.raise_for_status()
        image = Image.open(BytesIO(r.content))
        image.load()
        return image
    except (requests.RequestException, OSError, ValueError):
        return None


def get_best_thumbnail(info, fallback_url=None):
    """The largest thumbnail that actually downloads."""
    urls = [t.get('url') for t in reversed((info or {}).get('thumbnails') or [])]
    urls += [(info or {}).get('thumbnail'), fallback_url]
    for url in list(dict.fromkeys(u for u in urls if u))[:6]:
        image = fetch_image(url)
        if image:
            return image
    return None


_FRIENDLY_ERRORS = (
    (("sign in to confirm", "not a bot"), "YouTube is limiting this connection. Pick your browser under Settings → YouTube cookies, or try again later."),
    (("http error 403", "http error 429"), "YouTube refused the download. Try again in a few minutes."),
    (("private video",), "This video is private."),
    (("video unavailable", "has been removed"), "This video is no longer available."),
    (("age-restricted", "confirm your age"), "This video is age-restricted. Pick your browser under Settings → YouTube cookies."),
    (("could not copy", "cookie database", "cookies database"), "Could not read the browser's cookies. Close the browser and try again."),
    (("failed to resolve", "name resolution", "unable to connect", "getaddrinfo", "network is unreachable", "timed out"), "Could not reach YouTube. Check your internet connection."),
    (("no space left", "errno 28", "not enough space"), "Not enough space on the PSP."),
    (("input/output error", "errno 5]", "no such device", "errno 19]"), "The PSP was disconnected during the transfer."),
)


def friendly_error(error):
    """Turn a raw exception into something the user can act on."""
    text = str(error).strip()
    lowered = text.lower()
    for needles, message in _FRIENDLY_ERRORS:
        if any(n in lowered for n in needles):
            return message
    return text.replace("ERROR: ", "").splitlines()[0][:200] if text else type(error).__name__
