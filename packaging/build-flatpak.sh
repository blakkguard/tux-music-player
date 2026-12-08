#!/bin/sh
set -eu
umask 022

APP_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
APP_ID=io.github.blakkguard.TuxMusicPlayer
RUNTIME=org.kde.Platform
RUNTIME_VERSION=6.11
ARCH=x86_64
VERSION=$(sed -n 's/^Version: //p' "$APP_DIR/packaging/debian/control")
BUILD_DIR=$(mktemp -d "${TMPDIR:-/tmp}/tux-music-player-flatpak.XXXXXX")
trap 'rm -rf "$BUILD_DIR"' EXIT
trap 'exit 1' HUP INT TERM

flatpak build-init --arch="$ARCH" "$BUILD_DIR/app" "$APP_ID" "$RUNTIME" "$RUNTIME" "$RUNTIME_VERSION"
FILES="$BUILD_DIR/app/files"
mkdir -p "$FILES/lib/tux-music-player"
install -m 0644 "$APP_DIR"/*.py "$FILES/lib/tux-music-player/"
install -Dm755 "$APP_DIR/packaging/launcher" "$FILES/bin/tux-music-player"
install -Dm644 "$APP_DIR/README.md" "$FILES/share/doc/tux-music-player/README.md"
install -Dm644 "$APP_DIR/LICENSE" "$FILES/share/licenses/tux-music-player/LICENSE"
install -Dm644 "$APP_DIR/packaging/tux-music-player.svg" "$FILES/share/icons/hicolor/scalable/apps/$APP_ID.svg"
install -Dm644 "$APP_DIR/packaging/$APP_ID.metainfo.xml" "$FILES/share/metainfo/$APP_ID.metainfo.xml"
mkdir -p "$FILES/share/applications"
sed "s/^Icon=.*/Icon=$APP_ID/; s/^StartupWMClass=.*/StartupWMClass=$APP_ID/" \
    "$APP_DIR/packaging/tux-music-player.desktop" > "$FILES/share/applications/$APP_ID.desktop"

# The KDE runtime supplies Qt and FFmpeg. Install the Python dependencies.
python3 -m pip install --disable-pip-version-check --no-deps --only-binary=:all: \
    --require-hashes --implementation cp --python-version 3.13 --abi cp313 \
    --platform manylinux_2_34_x86_64 --platform manylinux2014_x86_64 --platform manylinux1_x86_64 \
    --no-compile --target "$FILES/lib/python3.13/site-packages" \
    --requirement "$APP_DIR/packaging/flatpak-requirements.txt"

flatpak build-finish --command=tux-music-player \
    --share=network --share=ipc --socket=wayland --socket=fallback-x11 \
    --socket=pulseaudio --device=dri --filesystem=xdg-music:ro \
    --talk-name=org.freedesktop.secrets \
    --own-name="org.mpris.MediaPlayer2.$APP_ID" \
    --env=QT_PLUGIN_PATH=/usr/lib/plugins \
    --env=PYTHONPATH=/app/lib/python3.13/site-packages "$BUILD_DIR/app"
flatpak build-export --arch="$ARCH" "$BUILD_DIR/repo" "$BUILD_DIR/app" stable
mkdir -p "$APP_DIR/dist"
flatpak build-bundle --arch="$ARCH" --runtime-repo=https://flathub.org/repo/flathub.flatpakrepo \
    "$BUILD_DIR/repo" "$APP_DIR/dist/tux-music-player-${VERSION%-*}-$ARCH.flatpak" "$APP_ID" stable
