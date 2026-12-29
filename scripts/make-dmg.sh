#!/bin/bash
# Builds a release and packs it into build/Karaoke-<version>.dmg.
set -euo pipefail
cd "$(dirname "$0")/.."
version="${1:?Usage: $0 <version>}"

./scripts/release-notes.sh "$version" >/dev/null  # no release without an entry in the changelog
uv run pytest -q
./scripts/build-app.sh "$version"

folder=$(mktemp -d)
trap 'rm -rf "$folder"' EXIT
ditto build/Karaoke.app "$folder/Karaoke.app"
ln -s /Applications "$folder/Applications"
hdiutil create -volname Karaoke -srcfolder "$folder" -format UDZO -ov -quiet "build/Karaoke-$version.dmg"
du -h "build/Karaoke-$version.dmg"
