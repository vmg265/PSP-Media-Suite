"""Checks GitHub for a newer release and installs it over the running app (Windows, Linux and macOS)."""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

import requests

from core.config import APP_VERSION, get_resource_path

REPO = "vmg265/PSP-Media-Suite"
LATEST_API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{REPO}/releases/latest"

ASSET_NAMES = {
    "win32": "PSP-Media-Suite-Win.exe",
    "linux": "PSP-Media-Suite-Linux.zip",
    "darwin": "PSP-Media-Suite-Mac.zip",
}
LINUX_BINARY = "app"
MAC_BUNDLE = "PSP-Media-Suite-Mac.app"

class UpdateError(Exception):
    """An update problem, worded for display to the user."""

def parse_version(tag):
    """'v1.8.3' -> (1, 8, 3). Returns None for anything that isn't a plain release version."""
    match = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.(\d+))?", tag or "")
    return tuple(int(p or 0) for p in match.groups()) if match else None

def check_for_update():
    """Returns {'version', 'url', 'size', 'sha256', 'page'} if a newer release is available, else None."""
    r = requests.get(LATEST_API, headers={"Accept": "application/vnd.github+json"}, timeout=10)
    r.raise_for_status()
    release = r.json()

    latest, current = parse_version(release.get("tag_name")), parse_version(APP_VERSION)
    if not latest or not current or latest <= current:
        return None

    # A release has no files until its builds finish: treat it as not available yet
    asset = next((a for a in release.get("assets", []) if a["name"] == ASSET_NAMES.get(sys.platform)), None)
    if not asset or not (asset.get("digest") or "").startswith("sha256:"):
        return None

    return {
        "version": release["tag_name"],
        "url": asset["browser_download_url"],
        "size": asset["size"],
        "sha256": asset["digest"].split(":", 1)[1],
        "page": release.get("html_url") or RELEASES_URL,
    }

def get_install_path():
    """The file (or .app bundle on macOS) to replace, or None when running from source."""
    if not getattr(sys, "frozen", False):
        return None
    exe = os.path.realpath(sys.executable)
    if sys.platform == "darwin":
        bundle = os.path.dirname(os.path.dirname(os.path.dirname(exe)))
        return bundle if bundle.endswith(".app") else None
    return exe

def _clean_env():
    """Environment for starting a separate copy of the app, without this copy's PyInstaller settings."""
    env = {k: v for k, v in os.environ.items() if k not in ("TCL_LIBRARY", "TK_LIBRARY")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    for var in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        original = env.pop(var + "_ORIG", None)
        env.pop(var, None)
        if original:
            env[var] = original
    return env

def _download(update, dest, on_progress):
    digest, done = hashlib.sha256(), 0
    with requests.get(update["url"], stream=True, timeout=30) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1024 * 256):
                f.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                on_progress(min(99, done * 100 // max(1, update["size"])))
    if digest.hexdigest() != update["sha256"]:
        raise UpdateError("The download was damaged. Please try again.")

def _unpack(archive, work_dir):
    """Returns the path of the new app inside work_dir."""
    if sys.platform == "win32":
        return archive
    if sys.platform == "darwin":
        # ditto keeps the permissions and links that zipfile drops
        subprocess.run(["ditto", "-x", "-k", archive, work_dir], check=True, capture_output=True)
        return os.path.join(work_dir, MAC_BUNDLE)
    with zipfile.ZipFile(archive) as z:
        new_app = z.extract(LINUX_BINARY, work_dir)
    os.chmod(new_app, 0o755)
    return new_app

def _executable_in(app_path):
    if sys.platform == "darwin":
        return os.path.join(app_path, "Contents", "MacOS", os.path.splitext(MAC_BUNDLE)[0])
    return app_path

def _swap(new_app, target):
    """Puts new_app in target's place, restoring the old one if that fails."""
    old = target + ".old"
    _remove(old)
    os.rename(target, old)  # Windows allows renaming a running .exe, but not overwriting it
    try:
        os.rename(new_app, target)
    except OSError:
        os.rename(old, target)
        raise
    try:
        _remove(old)
    except OSError:
        pass  # Still running on Windows: remove_old_version() deletes it on the next start

def _remove(path):
    if os.path.isdir(path):
        shutil.rmtree(path)
    elif os.path.exists(path):
        os.remove(path)

def install_update(update, on_progress=lambda pct: None):
    """Downloads, verifies and installs an update. The running app is untouched unless every step passes."""
    target = get_install_path()
    if not target:
        raise UpdateError("This copy can't update itself. Please download the new version instead.")

    try:
        # Next to the app, so that the final move is a plain rename on the same disk
        work_dir = tempfile.mkdtemp(prefix=".psp-ms-update-", dir=os.path.dirname(target))
    except OSError:
        hint = " Move the app to your Applications folder and try again." if sys.platform == "darwin" else ""
        raise UpdateError(f"No permission to update the app in its current folder.{hint}")

    try:
        archive = os.path.join(work_dir, ASSET_NAMES[sys.platform])
        _download(update, archive, on_progress)
        new_app = _unpack(archive, work_dir)
        test = subprocess.run([_executable_in(new_app), "--self-test"], env=_clean_env(), timeout=180,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if test.returncode != 0:
            raise UpdateError("The new version doesn't run on this computer. Your current version was kept.")
        _swap(new_app, target)
    except requests.RequestException:
        raise UpdateError("The download failed. Check your internet connection and try again.")
    except subprocess.TimeoutExpired:
        raise UpdateError("The new version didn't start in time. Your current version was kept.")
    except (OSError, KeyError, zipfile.BadZipFile, subprocess.CalledProcessError) as e:
        raise UpdateError(f"The update couldn't be installed: {e}")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

def start_new_version():
    """Starts the installed app as an independent process. The caller then exits."""
    target = get_install_path()
    cmd = ["open", "-n", target] if sys.platform == "darwin" else [target]
    subprocess.Popen(cmd, env=_clean_env(), start_new_session=True)

def remove_old_version():
    """Deletes the previous version left behind by an update on Windows."""
    target = get_install_path()
    if not target:
        return
    for _ in range(15):
        try:
            _remove(target + ".old")
            return
        except OSError:
            time.sleep(1)  # Windows keeps the file locked for a moment after the old version closes

def self_test():
    """Checks that the app and its bundled tools run. Returns a process exit code."""
    try:
        import ui.main_window  # noqa: F401
        import yt_dlp_ejs  # noqa: F401
        suffix = ".exe" if os.name == "nt" else ""
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        for tool, arg in (("ffmpeg", "-version"), ("ffprobe", "-version"), ("deno", "--version")):
            subprocess.run([get_resource_path(tool + suffix), arg], check=True, timeout=60, creationflags=flags,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"Self-test failed: {e}")
        return 1
    print(f"Self-test passed: {APP_VERSION}")
    return 0
