#!/bin/sh
set -eu
umask 022

APP_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
OUTPUT_DIR="$APP_DIR/dist"
BUILD_DIR=$(mktemp -d "${TMPDIR:-/tmp}/tux-music-player-deb.XXXXXX")
PACKAGE_ROOT="$BUILD_DIR/package"
trap 'rm -rf "$BUILD_DIR"' EXIT HUP INT TERM

mkdir -p "$PACKAGE_ROOT/DEBIAN" \
    "$PACKAGE_ROOT/usr/lib/tux-music-player" \
    "$PACKAGE_ROOT/usr/bin" \
    "$PACKAGE_ROOT/usr/share/applications" \
    "$PACKAGE_ROOT/usr/share/icons/hicolor/scalable/apps" \
    "$PACKAGE_ROOT/usr/share/doc/tux-music-player"
install -m 0644 "$APP_DIR/packaging/debian/control" "$PACKAGE_ROOT/DEBIAN/control"
install -m 0644 "$APP_DIR"/*.py "$PACKAGE_ROOT/usr/lib/tux-music-player/"
install -m 0644 "$APP_DIR/README.md" "$PACKAGE_ROOT/usr/share/doc/tux-music-player/README.md"
install -m 0644 "$APP_DIR/LICENSE" "$PACKAGE_ROOT/usr/share/doc/tux-music-player/copyright"
install -m 0755 "$APP_DIR/packaging/launcher" "$PACKAGE_ROOT/usr/bin/tux-music-player"
install -m 0644 "$APP_DIR/packaging/tux-music-player.desktop" \
    "$PACKAGE_ROOT/usr/share/applications/tux-music-player.desktop"
install -m 0644 "$APP_DIR/packaging/tux-music-player.svg" \
    "$PACKAGE_ROOT/usr/share/icons/hicolor/scalable/apps/tux-music-player.svg"

mkdir -p "$OUTPUT_DIR"
VERSION=$(sed -n 's/^Version: //p' "$PACKAGE_ROOT/DEBIAN/control")
OUTPUT_FILE="$OUTPUT_DIR/tux-music-player_${VERSION}_all.deb"
dpkg-deb --build --root-owner-group "$PACKAGE_ROOT" \
    "$OUTPUT_FILE"
printf 'Built %s\n' "$OUTPUT_FILE"
