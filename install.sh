#!/bin/bash
# Installs the newest Karaoke in /Applications.
#   curl -fsSL https://raw.githubusercontent.com/soudmaijer/karaoke/main/install.sh | bash
# macOS opens an app that was downloaded this way without the "not opened" dialog.
set -euo pipefail
releases=https://github.com/soudmaijer/karaoke/releases
app=/Applications/Karaoke.app

[ "$(uname -m)" = arm64 ] || { echo "Karaoke needs a Mac with an Apple chip." >&2; exit 1; }
if pgrep -f "/Karaoke.app/Contents/MacOS/Karaoke" >/dev/null; then
  echo "Close Karaoke first, then run this again." >&2
  exit 1
fi
page=$(curl -fsSLI -o /dev/null -w '%{url_effective}' "$releases/latest")
tag=${page##*/}
case "$tag" in v*) ;; *) echo "There is no release yet." >&2; exit 1 ;; esac

work=$(mktemp -d)
trap 'hdiutil detach "$work/image" -quiet 2>/dev/null || true; rm -rf "$work"' EXIT
echo "Downloading Karaoke ${tag#v}..."
curl -fsSL "$releases/download/$tag/Karaoke-${tag#v}.dmg" -o "$work/karaoke.dmg"
hdiutil attach "$work/karaoke.dmg" -nobrowse -quiet -mountpoint "$work/image"
rm -rf "$app"
ditto "$work/image/Karaoke.app" "$app"
echo "Installed $app"
open "$app"
