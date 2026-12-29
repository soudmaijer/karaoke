#!/bin/sh
# Builds the capture tool when needed and starts the karaoke. Extra arguments go to karaoke/app.py.
set -e
cd "$(dirname "$0")"
if [ ! -x build/capture ] || [ native/capture.swift -nt build/capture ]; then
  mkdir -p build
  swiftc -O native/capture.swift -o build/capture -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker native/Info.plist
  codesign --force --sign - build/capture
fi
exec uv run python -m karaoke "$@"
