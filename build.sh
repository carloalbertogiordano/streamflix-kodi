#!/bin/bash
# Packs the addon and the prebuilt backend (dist/streamflix-backend-linux-x64.tar.gz) into an installable zip.
set -euo pipefail
cd "$(dirname "$0")"
version=$(grep -oP '<addon [^>]*\bversion="\K[^"]+' plugin.video.streamflix/addon.xml)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -r plugin.video.streamflix "$work/"
rm -rf "$work/plugin.video.streamflix/__pycache__"
tar xzf dist/streamflix-backend-linux-x64.tar.gz -C "$work"
mv "$work/streamflix-backend" "$work/plugin.video.streamflix/backend"
out="$PWD/dist/plugin.video.streamflix-$version.zip"
rm -f "$out"
(cd "$work" && zip -qr "$out" plugin.video.streamflix)
echo "$out"
