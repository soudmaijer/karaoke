#!/bin/bash
# Makes the certificate that signs Karaoke.app, in the login keychain. Every release must be signed with the same one: macOS then
# keeps the permissions after an update, and the app only installs updates that carry this signature.
set -euo pipefail
NAME="Karaoke Local Signing"

if security find-identity -p codesigning | grep -q "$NAME"; then
  echo "The certificate '$NAME' already exists."
  exit 0
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cat > "$work/settings" <<END
[req]
distinguished_name = name
x509_extensions = use
prompt = no
[name]
CN = $NAME
[use]
basicConstraints = critical,CA:false
keyUsage = critical,digitalSignature
extendedKeyUsage = critical,codeSigning
END
openssl req -x509 -newkey rsa:2048 -nodes -keyout "$work/private" -out "$work/certificate" -days 3650 -config "$work/settings" 2>/dev/null
# Older encryption, which the keychain can read. The openssl of macOS uses it already and does not know the option.
legacy=$(openssl version | grep -q "^OpenSSL [3-9]" && echo -legacy || true)
openssl pkcs12 -export $legacy -inkey "$work/private" -in "$work/certificate" -out "$work/both.p12" -passout pass:temporary
security import "$work/both.p12" -k ~/Library/Keychains/login.keychain-db -P temporary -T /usr/bin/codesign
echo "Made '$NAME'."
