"""Expose playback on the desktop's MPRIS session bus."""

import asyncio
from hashlib import sha256
import logging
from math import isfinite

from dbus_next import NameFlag, RequestNameReply, Variant
from dbus_next.aio import MessageBus
from dbus_next.constants import PropertyAccess
from dbus_next.errors import DBusError, InvalidAddressError
from dbus_next.service import ServiceInterface, dbus_property, method, signal
from PyQt6.QtCore import QObject, Qt, QTimer


OBJECT_PATH = "/org/mpris/MediaPlayer2"
NO_TRACK = OBJECT_PATH + "/TrackList/NoTrack"
MICROSECONDS = 1_000_000


class MediaPlayer(ServiceInterface):
    def __init__(self, window, desktop_entry):
        super().__init__("org.mpris.MediaPlayer2")
        self.window = window
        self.desktop_entry = desktop_entry

    @method()
    def Raise(self):
        if self.window.isMinimized():
            self.window.setWindowState(self.window.windowState() & ~Qt.WindowState.WindowMinimized)
        else:
            self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    @method()
    def Quit(self):
        # Leave the window open until the D-Bus reply has gone out.
        QTimer.singleShot(150, self.window.close)

    @dbus_property(access=PropertyAccess.READ)
    def CanQuit(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanRaise(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def HasTrackList(self) -> "b":
        return False

    @dbus_property(access=PropertyAccess.READ)
    def Identity(self) -> "s":
        return "Tuxedo Music Player"

    @dbus_property(access=PropertyAccess.READ)
    def DesktopEntry(self) -> "s":
        return self.desktop_entry

    @dbus_property(access=PropertyAccess.READ)
    def SupportedUriSchemes(self) -> "as":
        return []

    @dbus_property(access=PropertyAccess.READ)
    def SupportedMimeTypes(self) -> "as":
        return []


class Playback(ServiceInterface):
    def __init__(self, window):
        super().__init__("org.mpris.MediaPlayer2.Player")
        self.window = window
        self.player = window.player
        self.published = {}
        self.player.seeked.connect(self.position_changed)

    @method()
    def Next(self):
        if self.CanGoNext:
            self.skip_to(self.window.current_queue_row + 1)

    @method()
    def Previous(self):
        if self.CanGoPrevious:
            self.skip_to(self.window.current_queue_row - 1)

    def skip_to(self, row):
        state = self.PlaybackStatus
        self.window.play_queue_row(row, autoplay=state != "Stopped", paused=state == "Paused")

    @method()
    def Play(self):
        if self.CanPlay and self.PlaybackStatus != "Playing":
            self.window.toggle_playback()

    @method()
    def Pause(self):
        if self.PlaybackStatus == "Playing":
            self.player.toggle()

    @method()
    def PlayPause(self):
        if self.CanPlay:
            self.window.toggle_playback()

    @method()
    def Stop(self):
        self.player.stop()

    @method()
    def Seek(self, offset: "x"):
        if self.CanSeek:
            target = max(0, self.Position + offset)
            if target > self.player.duration * MICROSECONDS:
                if self.CanGoNext:
                    self.Next()
                else:
                    self.Stop()
            else:
                self.player.seek(target // MICROSECONDS)

    @method()
    def SetPosition(self, track_id: "o", position: "x"):
        if self.CanSeek and self.track_id == track_id and 0 <= position <= self.player.duration * MICROSECONDS:
            self.player.seek(position // MICROSECONDS)

    @method()
    def OpenUri(self, uri: "s"):
        raise DBusError("org.freedesktop.DBus.Error.NotSupported", "Open music from the player's library.")

    @signal()
    def Seeked(self, position) -> "x":
        return position

    def position_changed(self, seconds):
        self.Seeked(seconds * MICROSECONDS)

    @property
    def track_id(self):
        song = self.window.current_song
        if not song:
            return NO_TRACK
        identity = f"{self.window.current_queue_row}:{song.get('id', '')}"
        return f"{OBJECT_PATH}/track/{sha256(identity.encode()).hexdigest()}"

    @dbus_property(access=PropertyAccess.READ)
    def PlaybackStatus(self) -> "s":
        if self.player.process is not None and self.player.process.poll() is None:
            return "Paused" if self.player.paused else "Playing"
        return "Stopped"

    @dbus_property(access=PropertyAccess.READ)
    def Metadata(self) -> "a{sv}":
        song = self.window.current_song
        metadata = {"mpris:trackid": Variant("o", self.track_id)}
        if song:
            metadata.update({
                "xesam:title": Variant("s", str(song.get("title") or "Unknown title")),
                "xesam:artist": Variant("as", [str(song["artist"])] if song.get("artist") else []),
                "xesam:album": Variant("s", str(song.get("album") or "")),
                "mpris:length": Variant("x", max(0, self.window.number(song.get("duration"), 0)) * MICROSECONDS),
            })
        return metadata

    @dbus_property()
    def Rate(self) -> "d":
        return 1.0

    @Rate.setter
    def Rate(self, value: "d"):
        if value == 0:
            self.Pause()
        elif value != 1.0:
            raise DBusError("org.freedesktop.DBus.Error.NotSupported", "Only normal playback speed is supported.")

    @dbus_property(access=PropertyAccess.READ)
    def MinimumRate(self) -> "d":
        return 1.0

    @dbus_property(access=PropertyAccess.READ)
    def MaximumRate(self) -> "d":
        return 1.0

    @dbus_property()
    def Volume(self) -> "d":
        return self.player.volume / 100

    @Volume.setter
    def Volume(self, value: "d"):
        if isfinite(value):
            self.window.volume_slider.setValue(round(max(0.0, min(value, 1.0)) * 100))

    @dbus_property(access=PropertyAccess.READ)
    def Position(self) -> "x":
        return self.player.position * MICROSECONDS

    @dbus_property(access=PropertyAccess.READ)
    def CanGoNext(self) -> "b":
        return 0 <= self.window.current_queue_row + 1 < len(self.window.playback_queue)

    @dbus_property(access=PropertyAccess.READ)
    def CanGoPrevious(self) -> "b":
        return self.window.current_queue_row > 0

    @dbus_property(access=PropertyAccess.READ)
    def CanPlay(self) -> "b":
        return bool(self.window.playback_queue)

    @dbus_property(access=PropertyAccess.READ)
    def CanPause(self) -> "b":
        return self.PlaybackStatus in ("Playing", "Paused")

    @dbus_property(access=PropertyAccess.READ)
    def CanSeek(self) -> "b":
        return self.CanPause and self.player.duration > 0

    @dbus_property(access=PropertyAccess.READ)
    def CanControl(self) -> "b":
        return True

    def publish(self, *_):
        properties = {
            name: getattr(self, name) for name in
            ("PlaybackStatus", "Metadata", "Volume", "CanGoNext", "CanGoPrevious", "CanPlay", "CanPause", "CanSeek")
        }
        changed = {name: value for name, value in properties.items() if self.published.get(name) != value}
        if changed:
            self.published = properties
            self.emit_properties_changed(changed)


class MprisService(QObject):
    def __init__(self, window, desktop_entry):
        super().__init__(window)
        self.loop = asyncio.new_event_loop()
        self.bus = None
        self.track_controls = Playback(window)
        self.player_controls = MediaPlayer(window, desktop_entry)
        # Flatpak grants ownership of org.mpris.MediaPlayer2.<app-id> and its subnames.
        self.service_name = f"org.mpris.MediaPlayer2.{desktop_entry.replace('-', '_')}"
        self.connect_task = self.loop.create_task(self.connect())
        self.timer = QTimer(self, interval=50)
        self.timer.timeout.connect(self.pump)
        self.timer.start()

    async def connect(self):
        try:
            self.bus = MessageBus()
            await self.bus.connect()
            self.bus.export(OBJECT_PATH, self.track_controls)
            self.bus.export(OBJECT_PATH, self.player_controls)
            result = await self.bus.request_name(self.service_name, NameFlag.DO_NOT_QUEUE)
            if result != RequestNameReply.PRIMARY_OWNER:
                self.bus.disconnect()
                self.timer.stop()
        except (DBusError, OSError, InvalidAddressError) as error:
            logging.info("MPRIS unavailable: %s", error)
            if self.bus:
                self.bus.disconnect()
            self.timer.stop()

    def pump(self):
        # Run ready D-Bus work on the GUI thread. Qt owns the outer event loop.
        if self.loop.is_running():
            return
        if self.bus and self.bus.connected:
            self.track_controls.publish()
        self.loop.call_soon(self.loop.stop)
        self.loop.run_forever()

    def close(self):
        self.timer.stop()
        if not self.connect_task.done():
            self.connect_task.cancel()
        if self.bus:
            self.bus.disconnect()
        if not self.loop.is_running():
            self.pump()
            self.loop.close()
