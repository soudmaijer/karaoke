#!/bin/bash
# Prints the notes of a release from CHANGELOG.md, and fails when the version has no entry.
set -euo pipefail
cd "$(dirname "$0")/.."
version="${1:?Usage: $0 <version>}"
awk -v version="$version" '
  /^## / { inside = ($2 == version); next }
  inside { print; if (/^- /) found = 1 }
  END { if (!found) exit 1 }
' CHANGELOG.md || { echo "CHANGELOG.md has no entry for $version" >&2; exit 1; }
echo
cat <<END
**Install:** \`brew install --cask soudmaijer/tap/karaoke\`, or without Homebrew:
\`curl -fsSL https://raw.githubusercontent.com/soudmaijer/karaoke/main/install.sh | bash\`

Needs a Mac with an Apple chip, macOS 14.2 or later and the Spotify app. At the first start it downloads a few GB. Two of the models it
downloads may only be used non-commercially. [All changes](https://github.com/soudmaijer/karaoke/blob/main/CHANGELOG.md)
END
