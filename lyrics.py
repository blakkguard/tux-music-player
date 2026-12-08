"""Dockable lyrics viewer backed by LRCLIB's public API."""

from bisect import bisect_right
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import re
from time import monotonic
import unicodedata
from urllib.parse import urlencode

from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QPalette, QTextCursor, QTextFormat
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import QDockWidget, QLabel, QPlainTextEdit, QTextEdit, QVBoxLayout, QWidget


PROVIDER = "https://lrclib.net"
TIMESTAMP = re.compile(r"\[(\d+):(\d{2}(?:\.\d+)?)\]")
LRC_LINE = re.compile(r"^((?:\[\d+:\d{2}(?:\.\d+)?\])+)(.*)$")
LRC_OFFSET = re.compile(r"^\[offset:([+-]?\d+)\]\s*$", re.IGNORECASE | re.MULTILINE)


@dataclass(frozen=True)
class Track:
    title: str
    artist: str
    album: str
    duration: int


def timed_lines(lyrics):
    offset = LRC_OFFSET.search(lyrics)
    offset_seconds = int(offset[1]) / 1000 if offset else 0
    lines = []
    for line in lyrics.splitlines():
        match = LRC_LINE.match(line.strip())
        if match:
            stamps, text = match.groups()
            for minutes, seconds in TIMESTAMP.findall(stamps):
                time = max(0, int(minutes) * 60 + float(seconds) - offset_seconds)
                lines.append((time, text.strip()))
    return sorted(lines, key=lambda line: line[0])


def normalized(text):
    return unicodedata.normalize("NFKC", " ".join(str(text or "").split())).casefold()


def best_match(track, records):
    title, artist, album = map(normalized, (track.title, track.artist, track.album))
    best = None
    best_score = None
    for record in records:
        if not isinstance(record, dict):
            continue
        if normalized(record.get("trackName")) != title or normalized(record.get("artistName")) != artist:
            continue
        same_album = bool(album) and normalized(record.get("albumName")) == album
        duration = record.get("duration")
        distance = abs(duration - track.duration) if track.duration and isinstance(duration, (int, float)) else float("inf")
        if not same_album and distance > 2:
            continue
        # Prefer lyrics timed to this recording. Allow plain lyrics from the same album.
        timed_match = distance <= 2 and bool(record.get("syncedLyrics"))
        if not (timed_match or record.get("plainLyrics") or record.get("instrumental")):
            continue
        score = (distance <= 2, same_album, timed_match, -distance)
        if best_score is None or score > best_score:
            best, best_score = record, score
    if best and not best_score[0]:
        return {**best, "syncedLyrics": None}
    return best


def retry_seconds(header, default):
    if header.isdigit():
        return int(header)
    if header:
        try:
            return max(0, (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            pass
    return default


class LyricsPanel(QDockWidget):
    def __init__(self, version, parent=None):
        super().__init__("Lyrics", parent)
        self.setAllowedAreas(Qt.DockWidgetArea.RightDockWidgetArea)
        self.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.setMinimumWidth(260)
        self.network = QNetworkAccessManager(self)
        self.user_agent = f"Tuxedo Music Player/{version} (https://github.com/blakkguard/tux-music-player)".encode()
        self.request_timer = QTimer(self, interval=350, singleShot=True)
        self.request_timer.timeout.connect(self.lookup)
        self.reply = None
        self.track = None
        self.cache = OrderedDict()
        self.retry_after = 0
        self.position = 0
        self.timestamps = []
        self.active_line = -1

        content = QWidget()
        layout = QVBoxLayout(content)
        self.heading = QLabel()
        self.heading.setTextFormat(Qt.TextFormat.PlainText)
        self.heading.setWordWrap(True)
        layout.addWidget(self.heading)
        self.body = QPlainTextEdit()
        self.body.setReadOnly(True)
        self.body.setAccessibleName("Song lyrics")
        layout.addWidget(self.body, 1)
        source = QLabel(f'<a href="{PROVIDER}">Lyrics from LRCLIB</a>')
        source.setOpenExternalLinks(True)
        layout.addWidget(source)
        self.setWidget(content)
        self.show_text("Play a song to see its lyrics.")

    def showEvent(self, event):
        super().showEvent(event)
        self.prepare_lookup()

    def hideEvent(self, event):
        self.cancel_lookup()
        super().hideEvent(event)

    def set_track(self, title, artist, album, duration):
        self.cancel_lookup()
        self.track = Track(title, artist, album, max(0, duration))
        self.position = 0
        self.heading.setText(f"{title}\n{artist}".strip())
        if self.isVisible():
            self.prepare_lookup()

    def cancel_lookup(self):
        self.request_timer.stop()
        reply, self.reply = self.reply, None
        if reply is not None:
            reply.abort()

    def prepare_lookup(self):
        if self.track is None:
            return
        if self.track in self.cache:
            self.cache.move_to_end(self.track)
            self.show_record(self.cache[self.track])
        elif not self.track.title or not self.track.artist:
            self.show_text("This song needs a title and artist to look up lyrics.")
        else:
            self.show_text("Looking up lyrics…")
            self.request_timer.start()

    def lookup(self):
        if monotonic() < self.retry_after:
            self.show_text("LRCLIB is busy. Reopen Lyrics in a moment to retry.")
            return
        self.request("/api/get", include_recording=True)

    def request(self, path, *, include_recording=False):
        params = {"track_name": self.track.title, "artist_name": self.track.artist}
        if include_recording:
            if self.track.album:
                params["album_name"] = self.track.album
            if 0 < self.track.duration <= 3600:
                params["duration"] = self.track.duration
        request = QNetworkRequest(QUrl(f"{PROVIDER}{path}?{urlencode(params)}"))
        request.setRawHeader(b"User-Agent", self.user_agent)
        request.setRawHeader(b"Accept", b"application/json")
        request.setTransferTimeout(8000)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy)
        reply = self.network.get(request)
        self.reply = reply
        reply.finished.connect(lambda: self.finish_request(reply, path))

    def finish_request(self, reply, path):
        try:
            if reply is not self.reply:
                return
            self.reply = None
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            if status in (429, 503):
                header = bytes(reply.rawHeader(b"Retry-After")).decode("ascii", errors="ignore").strip()
                self.retry_after = monotonic() + retry_seconds(header, 30 if status == 429 else 5)
                self.show_text("LRCLIB is busy. Reopen Lyrics in a moment to retry.")
                return
            if status == 404 and path == "/api/get":
                self.request("/api/search")
                return
            if status == 404:
                self.remember_record(None)
                return
            if reply.error() != QNetworkReply.NetworkError.NoError:
                self.show_text("Couldn’t reach LRCLIB. Reopen Lyrics to retry.")
                return
            try:
                payload = json.loads(bytes(reply.readAll()))
                if path == "/api/search" and isinstance(payload, list):
                    self.remember_record(best_match(self.track, payload))
                elif path == "/api/get" and isinstance(payload, dict):
                    if self.track.duration > 3600 and payload.get("duration") != self.track.duration:
                        self.remember_record(None)
                    else:
                        self.remember_record(payload)
                else:
                    self.show_text("LRCLIB returned an unexpected response.")
            except (ValueError, TypeError, AttributeError):
                self.show_text("LRCLIB returned an unexpected response.")
        finally:
            reply.deleteLater()

    def remember_record(self, record):
        self.cache[self.track] = record
        if len(self.cache) > 48:
            self.cache.popitem(last=False)
        self.show_record(record)

    def show_text(self, text):
        self.timestamps = []
        self.active_line = -1
        self.body.setExtraSelections([])
        self.body.setPlainText(text)

    def show_record(self, record):
        if not record:
            self.show_text("No lyrics found for this song.")
            return
        if record.get("instrumental"):
            self.show_text("Instrumental track.")
            return
        synced = record.get("syncedLyrics")
        lines = timed_lines(synced) if isinstance(synced, str) else []
        plain = record.get("plainLyrics")
        plain = plain.strip() if isinstance(plain, str) else ""
        self.show_text("\n".join(line for _, line in lines) if lines else (plain or "No lyrics found for this song."))
        self.timestamps = [time for time, _ in lines]
        self.set_position(self.position)

    def set_position(self, seconds):
        self.position = seconds
        if not self.isVisible():
            return
        line = bisect_right(self.timestamps, seconds) - 1
        if line == self.active_line:
            return
        self.active_line = line
        if line < 0:
            self.body.setExtraSelections([])
            return
        block = self.body.document().findBlockByNumber(line)
        cursor = QTextCursor(block)
        highlight = QTextEdit.ExtraSelection()
        highlight.cursor = cursor
        highlight.format.setBackground(self.body.palette().brush(QPalette.ColorRole.Highlight))
        highlight.format.setForeground(self.body.palette().brush(QPalette.ColorRole.HighlightedText))
        highlight.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        self.body.setExtraSelections([highlight])
        self.body.setTextCursor(cursor)
        self.body.centerCursor()
