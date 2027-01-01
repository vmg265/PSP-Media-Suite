#!/bin/bash
# Releases what is on main when yt-dlp has a new version, and does nothing otherwise.
# Such a release is the last one made by hand plus the date and time in UTC: v1.8.3 -> v1.8.3.20270104.0323.
# That sorts after v1.8.3 and before v1.8.4, and the first three numbers are never touched.
# With DRY_RUN=true it only says what it would do.
set -euo pipefail

say() {
    echo "$1"
    if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then echo "$1" >> "$GITHUB_STEP_SUMMARY"; fi
}
fail() { echo "::error::$1"; exit 1; }

# A tag pushed by a workflow does not start other workflows, so the build is started directly.
# It publishes the release once the Windows, Linux and Mac builds have all worked.
build() {
    local version=$1 ytdlp=$2 stamp=${1#*.*.*.}
    local made
    made=$(date -u -d "${stamp:0:8} ${stamp:9:2}:${stamp:11:2}" +'%-d %B %Y, %H:%M UTC')
    gh workflow run cloud-compiler.yml --ref "v$version" \
        -f title="v${version%.*.*} ($made)" \
        -f notes="Automatic update with yt-dlp $ytdlp, to keep YouTube downloads working.

Version $version, made on $made."
}

current=$(sed -n 's/^APP_VERSION = "v\(.*\)"$/\1/p' core/config.py)
[[ "$current" =~ ^([0-9]+\.[0-9]+\.[0-9]+)(\.[0-9]{8}\.[0-9]{4})?$ ]] || fail "APP_VERSION is not a plain release version: $current"
base=${BASH_REMATCH[1]}
automatic=${BASH_REMATCH[2]}
shipped=$(tr -d '[:space:]' < ytdlp-version.txt)
latest=$(curl -fsSL --retry 3 "${PYPI_URL:-https://pypi.org/pypi/yt-dlp/json}" |
    python3 -c 'import json, sys; print(json.load(sys.stdin)["info"]["version"])')
[[ "$latest" =~ ^[0-9]{4}\.[0-9]+\.[0-9]+$ ]] || fail "Unexpected yt-dlp version: $latest"

newest=$(printf '%s\n%s\n' "$shipped" "$latest" | sort -V | tail -1)
if [ "$newest" = "$shipped" ]; then
    # An earlier run may have made a version whose build then failed.
    if [ -n "$automatic" ] && ! gh release view "v$current" > /dev/null 2>&1; then
        say "v$current was never published. Building it again."
        if [ "${DRY_RUN:-false}" != true ]; then build "$current" "$shipped"; fi
        exit 0
    fi
    say "Nothing to do: v$current already has the newest yt-dlp ($shipped)."
    exit 0
fi

next="$base.$(date -u +%Y%m%d.%H%M)"
say "yt-dlp $shipped -> $latest: releasing v$next."
if [ "${DRY_RUN:-false}" = true ]; then exit 0; fi

echo "$latest" > ytdlp-version.txt
sed -i "s/^APP_VERSION = .*/APP_VERSION = \"v$next\"/" core/config.py
sed -i "s/^\*\*PSP Media Suite [0-9.]*\*\*$/**PSP Media Suite $next**/" README.md
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git commit -qam "Update yt-dlp to $latest: v$next"
git tag "v$next"
git push -q --atomic origin HEAD:main "v$next"
build "$next" "$latest"
