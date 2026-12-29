#!/bin/bash
# Points Homebrew at a release. Needs soudmaijer/homebrew-tap next to this folder; run it after "gh release create".
set -euo pipefail
cd "$(dirname "$0")/.."
version="${1:?Usage: $0 <version>}"
sha=$(shasum -a 256 "build/Karaoke-$version.dmg" | cut -d' ' -f1)
cat > ../homebrew-tap/Casks/karaoke.rb <<END
cask "karaoke" do
  version "$version"
  sha256 "$sha"

  url "https://github.com/soudmaijer/karaoke/releases/download/v#{version}/Karaoke-#{version}.dmg"
  name "Karaoke"
  desc "Sing along with any song in Spotify"
  homepage "https://github.com/soudmaijer/karaoke"

  # The app installs its own updates.
  auto_updates true
  depends_on arch: :arm64
  depends_on macos: :sonoma

  app "Karaoke.app"

  # The app is not notarized: without the quarantine flag macOS opens it without the "not opened" dialog.
  postflight do
    system_command "/usr/bin/xattr", args: ["-dr", "com.apple.quarantine", "#{appdir}/Karaoke.app"]
  end

  # The songs it learned, in ~/Library/Application Support/Karaoke/songs, are never removed.
  zap trash: [
    "~/Library/Application Support/Karaoke/packages",
    "~/Library/Application Support/Karaoke/python",
    "~/Library/Application Support/Karaoke/refiner-packages",
    "~/Library/Caches/Karaoke",
    "~/Library/Logs/Karaoke.log",
  ]
end
END
git -C ../homebrew-tap add Casks/karaoke.rb
git -C ../homebrew-tap commit -qm "chore: karaoke $version"
git -C ../homebrew-tap push -q
echo "Homebrew points at $version"
