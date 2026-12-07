#!/bin/sh
set -eu
umask 022

APP_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
VERSION=$(sed -n 's/^Version: //p' "$APP_DIR/packaging/debian/control")
BUILD_DIR=$(mktemp -d "${TMPDIR:-/tmp}/tux-music-player-rpm.XXXXXX")
trap 'rm -rf "$BUILD_DIR"' EXIT
trap 'exit 1' HUP INT TERM

cd "$APP_DIR"
mkdir -p dist
rpmbuild -bb --define "_topdir $BUILD_DIR" \
    --define "_tmppath $BUILD_DIR" \
    --define "_dbpath $BUILD_DIR/rpmdb" \
    --define "_sourcedir $APP_DIR" \
    --define "app_version ${VERSION%-*}" \
    --define "app_release ${VERSION##*-}" packaging/tux-music-player.spec
cp "$BUILD_DIR"/RPMS/noarch/*.rpm dist/
