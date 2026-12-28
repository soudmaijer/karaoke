#!/bin/sh
# Builds the capture tool when needed and starts the karaoke proof. Extra arguments go to karaoke.py.
set -e
cd "$(dirname "$0")"
if [ ! -x capture ] || [ capture.swift -nt capture ]; then
  swiftc -O capture.swift -o capture -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker Info.plist
  codesign --force --sign - capture
fi
exec uv run karaoke.py "$@"
