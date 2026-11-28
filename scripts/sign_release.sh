#!/bin/sh
# Sign every release file in a directory with a detached, ASCII-armored GPG signature.
#
# Usage: GPG_PRIVATE_KEY=... [GPG_PASSPHRASE=...] scripts/sign_release.sh DIR
#
# Writes FILE.asc next to each file, SHA256SUMS and its signature, and the signing
# public key as libre-vault-release-key.asc, then verifies every signature in a
# fresh keyring that holds only that public key.
set -eu

dir=${1:?usage: sign_release.sh DIR}
if [ -z "${GPG_PRIVATE_KEY:-}" ]; then
    echo 'sign_release.sh: GPG_PRIVATE_KEY is empty. Add the release signing key as a secret.' >&2
    exit 2
fi

work=$(mktemp -d)
trap 'GNUPGHOME="$work/sign" gpgconf --kill gpg-agent 2>/dev/null; GNUPGHOME="$work/verify" gpgconf --kill gpg-agent 2>/dev/null; rm -rf "$work"' EXIT
mkdir -m 700 "$work/sign" "$work/verify"
printf '%s\n' "$GPG_PRIVATE_KEY" > "$work/key.asc"
printf '%s' "${GPG_PASSPHRASE:-}" > "$work/passphrase"
chmod 600 "$work/key.asc" "$work/passphrase"

export GNUPGHOME="$work/sign"
gpg --batch --quiet --import "$work/key.asc"
rm -f "$work/key.asc"
fingerprint=$(gpg --batch --with-colons --list-secret-keys | awk -F: '/^fpr:/ {print $10; exit}')
if [ -z "$fingerprint" ]; then
    echo 'sign_release.sh: GPG_PRIVATE_KEY did not contain a secret key.' >&2
    exit 2
fi

sign() {
    gpg --batch --yes --pinentry-mode loopback --passphrase-file "$work/passphrase" \
        --local-user "$fingerprint" --armor --detach-sign --output "$1.asc" "$1"
}

cd "$dir"
rm -f ./*.asc SHA256SUMS
files=$(find . -maxdepth 1 -type f ! -name '.*' | sed 's|^\./||' | LC_ALL=C sort)
if [ -z "$files" ]; then
    echo "sign_release.sh: no files to sign in $dir" >&2
    exit 2
fi
for file in $files; do
    sign "$file"
done
# shellcheck disable=SC2086 # Release filenames contain no whitespace.
sha256sum $files > SHA256SUMS 2>/dev/null || shasum -a 256 $files > SHA256SUMS
sign SHA256SUMS
gpg --batch --armor --export "$fingerprint" > libre-vault-release-key.asc

# Verify with only the exported public key, as a downloader would.
export GNUPGHOME="$work/verify"
gpg --batch --quiet --import libre-vault-release-key.asc
for file in $files SHA256SUMS; do
    gpg --batch --verify "$file.asc" "$file"
done
echo "Signed with key $fingerprint"
