#!/bin/bash
# Releases what is on main with a fourth number (v1.8.3 -> v1.8.3.1 -> v1.8.3.2) when yt-dlp has a new version.
# The first three numbers are never touched: those versions are made by hand.
# Does nothing otherwise. With DRY_RUN=true it only says what it would do.
set -euo pipefail

say() {
    echo "$1"
    if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then echo "$1" >> "$GITHUB_STEP_SUMMARY"; fi
}
fail() { echo "::error::$1"; exit 1; }

# A tag pushed by a workflow does not start other workflows, so the build is started directly.
# It publishes the release once the Windows, Linux and Mac builds have all worked.
build() {
    gh workflow run cloud-compiler.yml --ref "v$1" \
        -f notes="Automatic update with yt-dlp $2, to keep YouTube downloads working."
}

current=$(sed -n 's/^APP_VERSION = "v\(.*\)"$/\1/p' core/config.py)
[[ "$current" =~ ^([0-9]+\.[0-9]+\.[0-9]+)(\.([0-9]+))?$ ]] || fail "APP_VERSION is not a plain release version: $current"
base=${BASH_REMATCH[1]}
number=${BASH_REMATCH[3]:-0}
shipped=$(tr -d '[:space:]' < ytdlp-version.txt)
latest=$(curl -fsSL --retry 3 "${PYPI_URL:-https://pypi.org/pypi/yt-dlp/json}" |
    python3 -c 'import json, sys; print(json.load(sys.stdin)["info"]["version"])')
[[ "$latest" =~ ^[0-9]{4}\.[0-9]+\.[0-9]+$ ]] || fail "Unexpected yt-dlp version: $latest"

newest=$(printf '%s\n%s\n' "$shipped" "$latest" | sort -V | tail -1)
if [ "$newest" = "$shipped" ]; then
    # An earlier run may have made a version whose build then failed.
    if git rev-parse -q --verify "refs/tags/v$current" > /dev/null && ! gh release view "v$current" > /dev/null 2>&1; then
        say "v$current was never published. Building it again."
        if [ "${DRY_RUN:-false}" != true ]; then build "$current" "$shipped"; fi
        exit 0
    fi
    say "Nothing to do: v$current already has the newest yt-dlp ($shipped)."
    exit 0
fi

while :; do
    number=$((number + 1))
    next="$base.$number"
    git rev-parse -q --verify "refs/tags/v$next" > /dev/null || break
done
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
