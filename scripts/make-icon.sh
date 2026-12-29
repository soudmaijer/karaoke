#!/bin/bash
# Turns karaoke/web/icon.svg into native/app/Karaoke.icns, in all sizes macOS asks for.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/Karaoke.iconset"
cat > "$work/draw.swift" <<'END'
import AppKit
let image = NSImage(contentsOfFile: CommandLine.arguments[1])!
for points in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let size = points * scale
        let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: size, pixelsHigh: size, bitsPerSample: 8, samplesPerPixel: 4,
                                      hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: bitmap)
        NSGraphicsContext.current!.imageInterpolation = .high
        image.draw(in: NSRect(x: 0, y: 0, width: size, height: size))
        let name = "icon_\(points)x\(points)\(scale == 2 ? "@2x" : "").png"
        try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[2] + "/" + name))
    }
}
END
swiftc "$work/draw.swift" -o "$work/draw"
"$work/draw" karaoke/web/icon.svg "$work/Karaoke.iconset"
iconutil -c icns "$work/Karaoke.iconset" -o native/app/Karaoke.icns
