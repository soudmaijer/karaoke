#!/bin/bash
# Builds build/Karaoke.app for Macs with an Apple chip.
#   ./scripts/build-app.sh 0.1.0    with its own copy of the code, to give to others
#   ./scripts/build-app.sh dev      runs the code in this folder, for development
set -euo pipefail
cd "$(dirname "$0")/.."
version="${1:?Usage: $0 <version | dev>}"
app=build/Karaoke.app
contents="$app/Contents"
target=arm64-apple-macos14.2

UV=0.14.0
UV_SHA=9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1

rm -rf "$app"
mkdir -p "$contents/MacOS" "$contents/Resources" "$contents/Helpers"
swiftc -O -target $target native/app/*.swift -o "$contents/MacOS/Karaoke"
cp native/app/Info.plist "$contents/"
cp native/app/Karaoke.icns "$contents/Resources/"

if [ "$version" = dev ]; then
  plutil -insert KaraokeFolder -string "$PWD" "$contents/Info.plist"
else
  plutil -replace CFBundleShortVersionString -string "$version" "$contents/Info.plist"
  plutil -replace CFBundleVersion -string "$version" "$contents/Info.plist"

  # uv gets Python and the packages at the first start.
  uv=build/uv-$UV
  if [ ! -x $uv/uv ]; then
    mkdir -p $uv
    curl -fsSL "https://github.com/astral-sh/uv/releases/download/$UV/uv-aarch64-apple-darwin.tar.gz" -o $uv/uv.tar.gz
    echo "$UV_SHA  $uv/uv.tar.gz" | shasum -a 256 -c - >/dev/null
    curl -fsSL "https://raw.githubusercontent.com/astral-sh/uv/$UV/LICENSE-MIT" -o $uv/LICENSE
    tar -xzf $uv/uv.tar.gz -C $uv --strip-components 1
  fi
  cp $uv/uv "$contents/Helpers/"
  cp $uv/LICENSE "$contents/Resources/LICENSE-uv"
  cp LICENSE "$contents/Resources/"

  swiftc -O -target $target native/capture.swift -o "$contents/Helpers/capture" \
    -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker native/Info.plist

  # Only what is in git, so nothing personal ends up in the app.
  git ls-files -z karaoke refiner pyproject.toml uv.lock | while IFS= read -r -d '' file; do
    mkdir -p "$contents/Resources/karaoke/$(dirname "$file")"
    cp "$file" "$contents/Resources/karaoke/$file"
  done
fi

identity="Karaoke Local Signing"
if ! security find-identity -p codesigning | grep -q "$identity"; then
  [ "$version" = dev ] || { echo "Run scripts/create-signing-certificate.sh first." >&2; exit 1; }
  identity=-
fi
for helper in "$contents/Helpers/"*; do
  if [ -f "$helper" ]; then codesign --force --sign "$identity" "$helper"; fi
done
codesign --force --sign "$identity" "$app"
codesign --verify --strict --deep "$app"
echo "Built $app ($version)"
