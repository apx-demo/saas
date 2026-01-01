#!/bin/sh
# Puts the published apx-launch into vendor/, where the Dockerfiles take it from: the npm package's file, checked against
# the SHA-512 pinned here. To upgrade, change both lines (`npm view @marsx-dev/apx-launch-linux-x64@<version>
# dist.integrity`, its base64 written as hex).
set -eu
VERSION=0.28.6
SHA512=918f2c98697f266890f42bde0a7778b709cc365387c7854ff6736318bd65acc697c91e986c5a29f1a0889a0e85236b9644ebf00c399f1f0ff150e5d119ce51c5
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fsSL --proto '=https' -o "$work/launcher.tgz" \
  "https://registry.npmjs.org/@marsx-dev/apx-launch-linux-x64/-/apx-launch-linux-x64-$VERSION.tgz"
echo "$SHA512  $work/launcher.tgz" | sha512sum -c -
tar -xzf "$work/launcher.tgz" -C "$work" package/bin/apx-launch
mkdir -p vendor
mv "$work/package/bin/apx-launch" vendor/apx-launch-linux-amd64
