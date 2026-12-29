#!/bin/sh
# Makes Karaoke.app, a window that runs the karaoke from this folder. Run it again after moving the folder.
set -e
cd "$(dirname "$0")"
app="${1:-$HOME/Applications}/Karaoke.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
swiftc -O native/window.swift -o "$app/Contents/MacOS/Karaoke"
cp native/App.plist "$app/Contents/Info.plist"
cp native/Karaoke.icns "$app/Contents/Resources/"
plutil -insert KaraokeFolder -string "$PWD" "$app/Contents/Info.plist"
codesign --force --sign - "$app"
echo "$app"
