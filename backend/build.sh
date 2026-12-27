#!/bin/bash
# Builds the backend from StreamFlix Desktop at backend/upstream-commit, plus kodi.patch.
# Needs git and a JDK 17 with jpackage. Usage: backend/build.sh [repository url or folder]
set -euo pipefail
cd "$(dirname "$0")/.."
source=${1:-https://github.com/MyLuxy/streamflix-desktop.git}
root=$PWD
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git clone -q --no-checkout "$source" "$work/src"
cd "$work/src"
git checkout -q "$(cat "$root/backend/upstream-commit")"
# Desktop listens on 127.0.0.1 only after v1.0.15. shortcut: remove this line once backend/upstream-commit is newer.
sed -i 's/"0\.0\.0\.0"/"127.0.0.1"/; s#//0\.0\.0\.0:#//127.0.0.1:#' desktop/src/main/kotlin/com/streamflixreborn/streamflix/desktop/Backend.kt
git apply "$root/backend/kodi.patch"
./gradlew :desktop:jpackageImage --no-configuration-cache --no-daemon --console=plain
image=desktop/build/jpackage/streamflix-backend
rm -f $image/lib/app/driver-bundle-*.jar  # 190 MB of browsers, disabled by the patch.
mkdir -p "$root/dist"
tar czf "$root/dist/streamflix-backend-linux-x64.tar.gz" -C "$(dirname $image)" streamflix-backend
