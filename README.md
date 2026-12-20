This app was created with Codex under the direction of Blakkguard.

# Tuxedo Music Player

A Qt 6 desktop music player for Navidrome and other Subsonic-compatible servers. The library is organized around artists: select an artist to show their albums and tracks, with the playlist alongside.

Local audio files from `~/Music` are scanned on startup and shown alongside server artists. Use **Settings → Local music folders…** to add or remove folders.

## Download

Download the x86-64 Flatpak bundle or a native `.deb` or `.rpm` package from the [latest GitHub release](https://github.com/blakkguard/tux-music-player/releases/latest). Use your package manager for a compatible native package, or follow the source instructions below.

## Run from source

- Python 3
- PyQt 6
- dbus-next for desktop media controls
- FFmpeg (`ffplay`) for audio playback
- Python `keyring` and a desktop keyring backend for saving passwords (optional)

Install the dependencies for your system and make sure `ffplay` is on `PATH`. Some FFmpeg builds distribute `ffplay` separately.

## Launch

From this directory, run:

```sh
python3 main.py
```

Choose **Connect to Navidrome** and enter the server URL, username, and password. The URL field is prefilled with `http://192.168.0.5:4533`; edit it if your server uses another address. The app remembers the URL and username. Select **Remember password** to save the password in the desktop system keyring.
When a saved password is available in the system keyring, the app connects to Navidrome automatically at startup.

## Playback

- Select an artist to show their albums and tracks. Search filters the artist list only.
- Double-click an artist or album to play its tracks without changing the playlist.
- Double-click a track to start there and continue through the rest of that album, without changing the playlist.
- Drag a song, artist, or album into the playlist to append it. Double-click a playlist track to start there and continue through the playlist.
- Right-click library artists, albums, and songs for Play, Append to Current Playlist, and playback controls. Right-click a playlist entry to play from it, remove it, or use playback controls.
- Choose **Save** to create a playlist on Navidrome. Clearing or editing the playlist does not stop or change the current playback sequence.
- Select a server playlist from **Saved playlists** and choose **Play saved** to play it without replacing the editable playlist.
- Selecting a server playlist loads its tracks into the editor. Choose **Delete saved** to remove that playlist from Navidrome.
- Use the **Volume** slider in the player bar to adjust playback volume.
- The player bar shows elapsed/total time (for example, `1:30/3:45`).
- Open **Settings → 10-band equalizer…** to choose a preset or adjust the 31 Hz to 16 kHz bands. Presets include Acoustic, Classical, Dance, Electronic, Hip-Hop, Jazz, Pop, Rock, Talk, and Vocal.
- Local tracks can be added to the editor and played. The editor can only be saved as a Navidrome playlist when all its songs are on the server.
- Tracks stay in album order. There are no global album or track sort modes.
- Use the player bar to pause, skip, seek, or star the current track.
- Use **Go to Now Playing** to jump to the current song’s album.
- Use **Lyrics** to open a panel beside the playlist. When it’s open, the player looks up the current song on [LRCLIB](https://lrclib.net/) and follows timed lyrics when available.
- Use the KDE Plasma taskbar or Media Player widget to control playback while the player is open.
- The player restores your browsing selection, artist filter, window layout, and playlist draft when reopened.

## Build packages

Build the package you need from the repository root.

```sh
sh packaging/build-deb.sh
sh packaging/build-rpm.sh
sh packaging/build-flatpak.sh
```

Builds go in `dist/`. The `.deb` build uses `dpkg-deb`, and the RPM build uses `rpmbuild`. The Flatpak build uses Python with pip, Flatpak, and the x86-64 KDE Platform 6.11 runtime from Flathub.
