#!/bin/bash
# Sets up PSP Media Suite from this folder on Linux and ChromeOS, and adds it to the app menu.
# An installed release (from install.sh) is left alone. Run it again after "git pull" to update.
set -e
here="$(cd "$(dirname "$0")" && pwd)"
apps="$HOME/.local/share/applications"
icons="$HOME/.local/share/icons/hicolor/512x512/apps"

if command -v apt-get >/dev/null; then
    echo "Installing what the app needs (this may ask for your password)..."
    # One broken software source from another program must not stop this: the packages come from
    # the system's own sources, and the next command fails by itself if those are the problem.
    sudo apt-get update -q || echo "Note: some software sources could not be refreshed. Carrying on."
    sudo apt-get install -y -q python3-venv ffmpeg libegl1 libgl1 libdbus-1-3 libxkbcommon-x11-0 \
        libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libxcb-xinerama0
else
    echo "Note: this system has no apt. Install Python 3.10 or newer and FFmpeg yourself if they are missing."
fi

if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    echo "Python 3.10 or newer is needed, but this is $(python3 --version)."
    exit 1
fi

echo "Downloading the app's Python packages..."
python3 -m venv "$here/.venv"
"$here/.venv/bin/pip" install -q --upgrade pip
"$here/.venv/bin/pip" install -q --upgrade -r "$here/requirements.txt"

mkdir -p "$apps" "$icons"
cp "$here/Icon.png" "$icons/psp-media-suite-v2.png"
# The PATH is for Deno, which YouTube downloads need and which lives beside Python.
cat > "$here/.venv/bin/psp-media-suite" <<LAUNCHER
#!/bin/bash
export PATH="$here/.venv/bin:\$PATH"
export QT_QPA_PLATFORM="\${QT_QPA_PLATFORM:-xcb;wayland}"
exec "$here/.venv/bin/python" "$here/app.py" "\$@"
LAUNCHER
chmod +x "$here/.venv/bin/psp-media-suite"
cat > "$apps/psp-media-suite-v2.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=PSP Media Suite 2
Comment=Copy music, videos and photos to your PSP
Exec="$here/.venv/bin/psp-media-suite"
Icon=psp-media-suite-v2
StartupWMClass=psp-media-suite
Terminal=false
Categories=AudioVideo;Utility;
DESKTOP
if command -v update-desktop-database >/dev/null; then update-desktop-database "$apps" || true; fi

echo
echo "Done. Open \"PSP Media Suite 2\" from your app menu, or run:"
echo "  $here/.venv/bin/psp-media-suite"
