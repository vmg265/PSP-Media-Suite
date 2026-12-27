"""The wireless page: search and download from the PSP's own web browser.

The PSP browser (NetFront) is from 2005, so pages are plain HTML tables with no
scripts, and progress is shown by reloading the page.
"""

import os
import shutil
import tempfile
import threading
import urllib.parse
import uuid
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from core import downloader
from core.config import clean_filename, format_time
from core.transfer import make_audio, make_video

PAGE = """<html><head><title>{title}</title>{head}</head>
<body bgcolor="#101418" text="#ffffff" link="#6cb6ff" vlink="#6cb6ff" style="font-family: sans-serif; font-size: 12px;">
{body}</body></html>"""
BUTTON = ('<a href="{href}" style="color: #ffffff; background-color: {color}; padding: 8px; '
          'text-decoration: none;"><b>&nbsp;{text}&nbsp;</b></a>')
BACK = '<a href="/">&laquo; New search</a>'


class PSPRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    @property
    def app(self):
        return self.server.controller

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        routes = {"/": self._home, "/search": self._search, "/dl": self._start,
                  "/status": self._status, "/serve_file": self._file}
        try:
            routes.get(url.path, self._missing)(query)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the PSP gives up on slow pages all the time
        except Exception as e:
            self.app.log(f"Wireless page error: {e}")
            self._page("Error", f"<h2>Something went wrong</h2><p>{escape(downloader.friendly_error(e))}</p>{BACK}")

    def _page(self, title, body, head="", status=200):
        data = PAGE.format(title=escape(title), head=head, body=body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _missing(self, query):
        self._page("Not found", f"<h2>Page not found</h2>{BACK}", status=404)

    def _home(self, query):
        self._page("PSP Media Suite", """<h2>PSP Media Suite</h2>
<p>Search for a song or video to save on this PSP.</p>
<form action="/search" method="get">
<input type="text" name="q" size="30"> <input type="submit" value="Search">
</form>""")

    def _search(self, query):
        text = query.get("q", "").strip()
        page = max(1, int(query["page"])) if query.get("page", "").isdigit() else 1
        if not text:
            return self._home(query)
        self.app.log(f"PSP searched for “{text}”")
        per_page = 10
        found = downloader.search(text, self.app.settings.browser, limit=page * per_page)
        rows = []
        for entry in found["entries"][(page - 1) * per_page:]:
            if entry["is_playlist"]:
                continue
            args = urllib.parse.urlencode({k: entry[k] for k in ("url", "title", "artist", "thumb")})
            links = "<br><br>".join(
                f'<a href="{escape(f"/dl?type={kind}&{args}")}"><font color="{color}"><b>{label}</b></font></a>'
                for kind, color, label in (("audio", "#7ee2a8", "Music"), ("video", "#ffb86b", "Video")))
            about = " · ".join(filter(None, (entry["artist"], format_time(entry["duration"]))))
            rows.append(f'<tr><td><b>{escape(entry["title"][:60])}</b><br>'
                        f'<font color="#9aa7b4">{escape(about)}</font></td>'
                        f'<td width="80" align="center">{links}</td></tr>')
        table = f'<table width="100%" cellpadding="6" cellspacing="0" border="1" bordercolor="#2b3540">{"".join(rows)}</table>'
        more = ""
        if found["more"]:
            href = escape(f"/search?{urllib.parse.urlencode({'q': text, 'page': page + 1})}")
            more = f"<p align=\"center\">{BUTTON.format(href=href, color='#2f6fdb', text='More results')}</p>"
        self._page(text, f"<h3>{escape(text)}</h3>{BACK}<br><br>{table if rows else '<p>Nothing found.</p>'}{more}")

    def _start(self, query):
        kind = "video" if query.get("type") == "video" else "audio"
        url = query.get("url", "")
        if urllib.parse.urlparse(url).hostname not in ("www.youtube.com", "youtube.com", "music.youtube.com", "youtu.be"):
            return self._missing(query)
        task_id = self.app.begin(kind, url, query.get("title") or "Untitled", query.get("artist", ""), query.get("thumb", ""))
        self.send_response(302)
        self.send_header("Location", f"/status?id={task_id}")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _status(self, query):
        task_id = query.get("id", "")
        task = self.app.tasks.get(task_id)
        if not task:
            return self._missing(query)
        title = f"<p><b>{escape(task['title'][:60])}</b></p>"
        if task["status"] == "working":
            self._page("Please wait", f"<center><h2>Please wait</h2>{title}<p>{escape(task['stage'])}</p>"
                       '<p><font color="#9aa7b4">This page reloads by itself.</font></p></center>',
                       head='<meta http-equiv="refresh" content="4">')
        elif task["status"] == "failed":
            self._page("Error", f"<center><h2>That did not work</h2>{title}<p>{escape(task['error'])}</p>{BACK}</center>")
        else:
            folder = "MUSIC" if task["kind"] == "audio" else "VIDEO"
            links = [BUTTON.format(href=f"/serve_file?id={task_id}", color="#2f6fdb", text="Save file")]
            note = f"Save it in the <b>{folder}</b> folder."
            if task["thm"]:
                links.append(BUTTON.format(href=f"/serve_file?id={task_id}&amp;ext=thm", color="#b3591f", text="Save thumbnail"))
                note = "Save both in the <b>VIDEO</b> folder to see the picture in the menu."
            self._page("Ready", f"<center><h2>Ready</h2>{title}<p>{note}</p><br>{'<br><br><br>'.join(links)}<br><br><br>{BACK}</center>")

    def _file(self, query):
        task = self.app.tasks.get(query.get("id", ""))
        path = task and task["thm" if query.get("ext") == "thm" else "file"]
        if not path or not os.path.isfile(path):
            return self._missing(query)
        name = os.path.basename(path)
        # Old browsers read the plain name; it has to be ASCII to survive the header.
        plain = name.encode("ascii", "ignore").decode().strip() or f"PSP{os.path.splitext(name)[1]}"
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", f'attachment; filename="{plain}"')
        self.send_header("Content-Length", str(os.path.getsize(path)))
        self.end_headers()
        with open(path, "rb") as f:
            shutil.copyfileobj(f, self.wfile)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, address reuse would let two programs share the port silently.
    allow_reuse_address = os.name != "nt"

    def __init__(self, address, controller):
        super().__init__(address, PSPRequestHandler)
        self.controller = controller


class PSPWebServer:
    """Starts and stops the wireless page, and prepares the files it offers."""

    def __init__(self, settings, on_log=None):
        self.settings = settings
        self.log = on_log or (lambda message: None)
        self.tasks = {}
        self._server = None
        self._folder = None

    @property
    def running(self):
        return self._server is not None

    def start(self):
        """Raises OSError when the port is taken."""
        if self.running:
            return
        self._server = _Server(("0.0.0.0", self.settings.server_port), self)
        self._folder = tempfile.TemporaryDirectory(prefix="pspms-web-", ignore_cleanup_errors=True)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        self.log(f"Wireless page started on port {self.port}")

    @property
    def port(self):
        return self._server.server_address[1] if self._server else self.settings.server_port

    def stop(self):
        if not self.running:
            return
        server, self._server = self._server, None
        server.shutdown()
        server.server_close()
        self.tasks.clear()
        self._folder.cleanup()
        self.log("Wireless page stopped")

    def begin(self, kind, url, title, artist, thumb):
        task_id = uuid.uuid4().hex[:8]
        self.tasks[task_id] = {"kind": kind, "title": title, "status": "working", "stage": "Starting",
                               "file": None, "thm": None, "error": ""}
        self.log(f"PSP asked for “{title}”")
        threading.Thread(target=self._prepare, args=(self.tasks[task_id], task_id, url, artist, thumb), daemon=True).start()
        return task_id

    def _prepare(self, task, task_id, url, artist, thumb):
        folder = os.path.join(self._folder.name, task_id)
        s = self.settings

        def progress(stage, p):
            task["stage"] = f"{stage} {int(p * 100)}%"

        try:
            os.makedirs(folder)
            name = os.path.join(folder, clean_filename(task["title"], 80))
            common = {"url": url, "thumb": thumb, "browser": s.browser, "on_progress": progress,
                      "cancelled": lambda: not self.running}
            if task["kind"] == "audio":
                made = make_audio(folder, title=task["title"], artist=artist, bitrate=s.audio_bitrate, **common)
                os.replace(made, name + ".mp3")
                task["file"] = name + ".mp3"
            else:
                made, thm = make_video(folder, quality=s.video_quality, fit=s.video_fit, **common)
                os.replace(made, name + ".mp4")
                if thm:
                    os.replace(thm, name + ".thm")
                    task["thm"] = name + ".thm"
                task["file"] = name + ".mp4"
            for leftover in os.listdir(folder):
                if leftover.startswith("source."):
                    os.remove(os.path.join(folder, leftover))
            task["status"] = "ready"
            self.log(f"Ready for the PSP: {task['title']}")
        except Exception as e:
            task["error"] = downloader.friendly_error(e)
            task["status"] = "failed"
            self.log(f"Failed for the PSP: {task['title']}: {task['error']}")
