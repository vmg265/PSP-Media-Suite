"""Build check: installs the packaged release file over a running copy of the app, as the updater does for users.

Usage: python tests/check_install.py <release file> <built app>
"""

import hashlib
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import updater  # noqa: E402

def main(release_file, built_app):
    release_file = os.path.abspath(release_file)
    with open(release_file, "rb") as f:
        sha256 = hashlib.sha256(f.read()).hexdigest()

    def handler(*args):
        return http.server.SimpleHTTPRequestHandler(*args, directory=os.path.dirname(release_file))

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    update = {
        "url": f"http://127.0.0.1:{server.server_port}/{os.path.basename(release_file)}",
        "size": os.path.getsize(release_file),
        "sha256": sha256,
    }

    folder = tempfile.mkdtemp()
    target = os.path.join(folder, os.path.basename(built_app))
    if os.path.isdir(built_app):
        shutil.copytree(built_app, target, symlinks=True)
        marker = os.path.join(target, "old-version")
        open(marker, "w").close()
    else:
        shutil.copy2(built_app, target)
        marker = None
    before = os.stat(target).st_ino

    running = subprocess.Popen([updater._executable_in(target)])
    try:
        try:
            running.wait(15)
            print("Note: the app didn't stay open here, so this isn't testing a running copy")
        except subprocess.TimeoutExpired:
            print("The old version is running")
        updater.get_install_path = lambda: target
        updater.install_update(update)
        assert os.stat(target).st_ino != before, "The app was not replaced"
        assert not marker or not os.path.exists(marker), "The old bundle is still in place"
        subprocess.run([updater._executable_in(target), "--self-test"], check=True, timeout=180)
    finally:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(running.pid)], capture_output=True)
        else:
            running.terminate()
        running.wait(30)

    updater.remove_old_version()
    left = os.listdir(folder)
    assert left == [os.path.basename(target)], f"Files left behind: {left}"
    print("Install check passed")

if __name__ == "__main__":
    main(*sys.argv[1:])
