"""Background scanner for local audio files using ffprobe metadata."""

import json
import os
import shutil
import subprocess
from pathlib import Path

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal


AUDIO_EXTENSIONS = {
    ".aac", ".aiff", ".alac", ".ape", ".flac", ".m4a", ".mp3", ".ogg",
    ".opus", ".wav", ".wma",
}


class _ScanSignals(QObject):
    complete = pyqtSignal(int, object)


class _ScanTask(QRunnable):
    def __init__(self, generation, folders, signals):
        super().__init__()
        self.generation = generation
        self.folders = folders
        self.signals = signals

    def run(self):
        songs = []
        seen = set()
        if shutil.which("ffprobe"):
            for folder in self.folders:
                root = Path(folder).expanduser()
                if not root.is_dir():
                    continue
                for directory, _, filenames in os.walk(root, onerror=lambda _error: None):
                    for filename in filenames:
                        path = Path(directory) / filename
                        if path.suffix.casefold() not in AUDIO_EXTENSIONS:
                            continue
                        resolved_path = str(path.resolve())
                        if resolved_path in seen:
                            continue
                        seen.add(resolved_path)
                        song = self.read_song(path)
                        if song:
                            songs.append(song)
        songs.sort(key=lambda song: (
            song["_libraryArtist"].casefold(), song["album"].casefold(),
            song.get("discNumber", 1), song.get("track", 0), song["title"].casefold(),
        ))
        self.signals.complete.emit(self.generation, songs)

    @staticmethod
    def read_song(path):
        try:
            result = subprocess.run(
                [
                    "ffprobe", "-v", "error", "-show_entries",
                    "format=duration:format_tags=title,artist,album,album_artist,track,disc,date,year,genre:"
                    "stream_tags=title,artist,album,album_artist,track,disc,date,year,genre",
                    "-of", "json", str(path),
                ],
                capture_output=True, text=True, timeout=12, check=True,
            )
            info = json.loads(result.stdout)
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            return None

        media = info.get("format", {})
        raw_tags = {}
        for stream in info.get("streams", []):
            raw_tags.update(stream.get("tags", {}))
        raw_tags.update(media.get("tags", {}))
        tags = {str(key).casefold(): str(value) for key, value in raw_tags.items()}
        track_artist = tags.get("artist", "").strip()
        library_artist = (tags.get("album_artist") or track_artist or "Unknown Artist").strip()
        album = (tags.get("album") or path.parent.name or "Unknown Album").strip()
        title = (tags.get("title") or path.stem).strip()
        try:
            duration = int(float(media.get("duration", 0)))
        except (TypeError, ValueError):
            duration = 0

        def first_number(value, default=0):
            try:
                return int(str(value).split("/", 1)[0].split(".", 1)[0])
            except (TypeError, ValueError):
                return default

        year_tag = tags.get("date") or tags.get("year", "")
        year = first_number(year_tag[:4], None) if year_tag else None
        album_key = f"{library_artist.casefold()}::{album.casefold()}"
        resolved = str(path.resolve())
        return {
            "id": f"local:{resolved}",
            "path": resolved,
            "isLocal": True,
            "title": title,
            "artist": track_artist or library_artist,
            "_libraryArtist": library_artist,
            "albumArtist": library_artist,
            "album": album,
            "albumId": f"local-album:{album_key}",
            "duration": duration,
            "track": first_number(tags.get("track")),
            "discNumber": first_number(tags.get("disc"), 1),
            "year": year,
            "genre": tags.get("genre", ""),
        }


class LocalLibraryScanner(QObject):
    scan_finished = pyqtSignal(int, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.generation = 0
        self._tasks = {}

    def scan(self, folders):
        self.generation += 1
        generation = self.generation
        signals = _ScanSignals(self)
        task = _ScanTask(generation, list(folders), signals)
        self._tasks[generation] = task
        signals.complete.connect(self._completed)
        self.pool.start(task)
        return generation

    def _completed(self, generation, songs):
        self._tasks.pop(generation, None)
        self.scan_finished.emit(generation, songs)
