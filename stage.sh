#!/bin/sh
# Puts the published apx-launch into vendor/, where the Dockerfiles take it from: the npm package's file, checked against
# the SHA-512 pinned here. To upgrade, change both lines (`npm view @marsx-dev/apx-launch-linux-x64@<version>
# dist.integrity`, its base64 written as hex).
set -eu
VERSION=0.31.2
SHA512=f30a1fc5c3c154586d7cb5a4d2b46063c87d72c886f31edfda8581350cd50d0053abbbb5310243ef3f7d4683679088e058c9c39ac29b4dbb7ab665ddffc54af8
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fsSL --proto '=https' -o "$work/launcher.tgz" \
  "https://registry.npmjs.org/@marsx-dev/apx-launch-linux-x64/-/apx-launch-linux-x64-$VERSION.tgz"
echo "$SHA512  $work/launcher.tgz" | sha512sum -c -
tar -xzf "$work/launcher.tgz" -C "$work" package/bin/apx-launch
mkdir -p vendor
mv "$work/package/bin/apx-launch" vendor/apx-launch-linux-amd64
