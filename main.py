#!/usr/bin/env python3
"""Artist-first PyQt music player for Navidrome and Subsonic servers."""
import os
import sys
from pathlib import Path

from PyQt6.QtCore import QByteArray, QItemSelectionModel, Qt, QSettings, QSignalBlocker, QTimer
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFormLayout,
    QAbstractItemView, QCheckBox, QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QFileDialog, QMainWindow, QMessageBox, QInputDialog, QListWidget, QListWidgetItem,
    QMenu, QPushButton, QSlider, QSplitter, QStyleFactory, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget)

if __package__:
    from .player import FFplayController
    from .subsonic import SubsonicClient
    from .widgets import DraggableLibraryList, DraggableSongsTable, PlaylistList
    from .local_library import LocalLibraryScanner
    from .lyrics import LyricsPanel
    from .version import APP_VERSION
else:
    from player import FFplayController
    from subsonic import SubsonicClient
    from widgets import DraggableLibraryList, DraggableSongsTable, PlaylistList
    from local_library import LocalLibraryScanner
    from lyrics import LyricsPanel
    from version import APP_VERSION

try:
    import keyring
except ImportError:
    keyring = None


SETTINGS_ORGANIZATION = "Blakkguard"
SETTINGS_APPLICATION = "Music"
LEGACY_SETTINGS = ("RufinQt", "MusicClient")


STYLE = """
QFrame#panel { border: 1px solid palette(mid); border-radius: 5px; }
QFrame#player { border-top: 1px solid palette(mid); }
QSplitter::handle { background: transparent; border: none; }
QLabel#muted { color: palette(mid); }
QLabel#timer { color: palette(text); font-weight: 600; }
QLabel#section { font-size: 12pt; font-weight: 600; }
QLabel#cover { background: palette(alternate-base); border-radius: 4px; color: palette(text); font-size: 28pt; }
QPushButton#play { font-weight: 700; }
"""


class ServerDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Connect to Navidrome / Subsonic")
        form = QFormLayout(self)
        form.setContentsMargins(4, 4, 4, 4)
        form.setSpacing(4)
        settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
        saved_url = str(settings.value("server/url", "") or "")
        if not saved_url:
            legacy = QSettings(*LEGACY_SETTINGS)
            saved_url = str(legacy.value("server/url", "") or "")
            if "localhost" in saved_url or "127.0.0.1" in saved_url:
                saved_url = ""
        if not saved_url:
            saved_url = "http://192.168.0.5:4533"
        self.url = QLineEdit(saved_url)
        self.url.setPlaceholderText("http://192.168.0.5:4533")
        self.user = QLineEdit()
        saved_user = str(settings.value("server/username", "") or "")
        self.user.setText(saved_user)
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.remember_credentials = QCheckBox("Remember username and password in the system keyring")
        self.remember_credentials.setEnabled(keyring is not None)
        if keyring is None:
            self.remember_credentials.setText("Remember password (install python3-keyring first)")
            self.remember_credentials.setToolTip("Passwords are not saved in plain text settings.")
        else:
            try:
                self.password.setText(keyring.get_password("TuxDLM Navidrome", saved_user) or "")
                self.remember_credentials.setChecked(bool(self.password.text()))
            except Exception:
                self.remember_credentials.setChecked(False)
        url_box = QVBoxLayout()
        url_box.setSpacing(2)
        url_box.addWidget(self.url)
        url_hint = QLabel(
            "Using your Navidrome server at 192.168.0.5 on port 4533. "
            "Change the address or port if needed."
        )
        url_hint.setWordWrap(True)
        url_hint.setObjectName("muted")
        url_box.addWidget(url_hint)
        form.addRow("Server URL", url_box)
        form.addRow("Username", self.user)
        form.addRow("Password", self.password)
        form.addRow(self.remember_credentials)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)


class LocalMusicFoldersDialog(QDialog):
    def __init__(self, folders, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Local music folders")
        self.resize(500, 340)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)
        layout.addWidget(QLabel("Folders included in your music library:"))
        self.folder_list = QListWidget()
        self.folder_list.addItems(folders)
        layout.addWidget(self.folder_list, 1)
        actions = QHBoxLayout()
        actions.setSpacing(3)
        add_button = QPushButton("Add folder…")
        add_button.clicked.connect(self.add_folder)
        remove_button = QPushButton("Remove")
        remove_button.clicked.connect(self.remove_selected)
        actions.addWidget(add_button)
        actions.addWidget(remove_button)
        actions.addStretch()
        layout.addLayout(actions)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Add music folder", str(Path.home() / "Music"))
        if folder and not self.folder_list.findItems(folder, Qt.MatchFlag.MatchExactly):
            self.folder_list.addItem(folder)

    def remove_selected(self):
        for item in self.folder_list.selectedItems():
            self.folder_list.takeItem(self.folder_list.row(item))

    def folders(self):
        return [self.folder_list.item(index).text() for index in range(self.folder_list.count())]


EQ_FREQUENCIES = (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
EQ_BANDS = ("31", "62", "125", "250", "500", "1k", "2k", "4k", "8k", "16k")
EQ_PRESETS = {
    "Flat": (0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    "Acoustic": (4, 3, 2, 1, 0, 1, 2, 3, 2, 1),
    "Classical": (4, 3, 2, 1, -1, -1, 0, 2, 3, 4),
    "Dance": (5, 4, 2, 0, 0, -2, -1, 1, 3, 4),
    "Deep": (5, 4, 3, 1, -1, -1, 0, 2, 3, 3),
    "Electronic": (4, 3, 1, 0, -2, 1, 1, 2, 3, 4),
    "Hip-Hop": (5, 4, 2, 3, -1, -1, 1, 0, 2, 3),
    "Jazz": (4, 3, 1, 2, -2, -2, 0, 1, 3, 4),
    "Pop": (-1, 1, 3, 4, 2, 0, -1, -1, 1, 2),
    "Rock": (4, 3, -2, -3, -1, 1, 3, 4, 4, 4),
    "Talk": (-4, -2, 0, 2, 3, 3, 2, 1, 0, -1),
    "Vocal": (-2, -1, 0, 2, 3, 3, 2, 1, 0, -1),
}


class EqualizerDialog(QDialog):
    def __init__(self, preset, gains, apply_callback, parent=None):
        super().__init__(parent)
        self.setWindowTitle("10-band equalizer")
        self.setMinimumWidth(620)
        self.apply_callback = apply_callback
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)
        preset_row = QHBoxLayout()
        preset_row.setSpacing(3)
        preset_row.addWidget(QLabel("Preset"))
        self.preset_combo = QComboBox()
        self.preset_combo.addItems([*EQ_PRESETS, "Custom"])
        self.preset_combo.setCurrentText(preset if preset in EQ_PRESETS else "Custom")
        self.preset_combo.currentTextChanged.connect(self.select_preset)
        preset_row.addWidget(self.preset_combo, 1)
        layout.addLayout(preset_row)

        bands = QHBoxLayout()
        bands.setSpacing(4)
        self.band_sliders = []
        self.band_values = []
        for index, name in enumerate(EQ_BANDS):
            column = QVBoxLayout()
            column.setSpacing(3)
            value_label = QLabel("0 dB")
            value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            slider = QSlider(Qt.Orientation.Vertical)
            slider.setRange(-12, 12)
            slider.setTickPosition(QSlider.TickPosition.TicksBothSides)
            slider.setTickInterval(6)
            slider.setMinimumHeight(190)
            slider.setValue(gains[index] if index < len(gains) else 0)
            slider.valueChanged.connect(lambda value, i=index: self.band_changed(i, value))
            frequency = QLabel(name)
            frequency.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(value_label)
            column.addWidget(slider, 1, Qt.AlignmentFlag.AlignHCenter)
            column.addWidget(frequency)
            bands.addLayout(column, 1)
            self.band_sliders.append(slider)
            self.band_values.append(value_label)
            value_label.setText(f"{slider.value():+d} dB")
        layout.addLayout(bands)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save
        )
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def select_preset(self, name):
        values = EQ_PRESETS.get(name)
        if values is None:
            return
        self.loading_preset = True
        for slider, value in zip(self.band_sliders, values):
            slider.setValue(value)
        self.loading_preset = False

    def band_changed(self, index, value):
        self.band_values[index].setText(f"{value:+d} dB")
        if not getattr(self, "loading_preset", False) and self.preset_combo.currentText() != "Custom":
            self.preset_combo.blockSignals(True)
            self.preset_combo.setCurrentText("Custom")
            self.preset_combo.blockSignals(False)

    def save(self):
        gains = [slider.value() for slider in self.band_sliders]
        self.apply_callback(self.preset_combo.currentText(), gains)
        self.accept()


class MusicWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Tuxedo Music Player")
        self.client = SubsonicClient(self)
        self.client.request_failed.connect(self.show_request_error)
        self.player = FFplayController(self)
        settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
        self.library_settings = settings
        self.last_artist_key = settings.value("library/lastArtist", "", type=str)
        self.last_album_id = settings.value("library/lastAlbum", "", type=str)
        self.last_song_id = settings.value("library/lastSong", "", type=str)
        self.session_save = QTimer(self, singleShot=True, interval=350)
        self.session_save.timeout.connect(self.save_view)
        try:
            self.eq_gains = [max(-12, min(12, int(value))) for value in settings.value("player/equalizerGains", [0] * 10)]
        except (TypeError, ValueError):
            self.eq_gains = [0] * 10
        self.eq_gains = (self.eq_gains + [0] * 10)[:10]
        self.eq_preset = str(settings.value("player/equalizerPreset", "Flat"))
        self.player.set_equalizer(self.eq_gains)
        self.player.playback_finished.connect(self.play_next)
        self.player.playback_state_changed.connect(self.update_play_button)
        self.player.position_changed.connect(self.update_position)
        self.player.playback_error.connect(self.show_playback_error)
        self.server = None
        self.songs = []
        self.remote_artists = []
        self.local_songs = []
        self.local_folders = self.read_local_folders()
        self.local_scanner = LocalLibraryScanner(self)
        self.local_scanner.scan_finished.connect(self.local_library_loaded)
        self.selected_artist_key = None
        self.loaded_saved_playlist_id = None
        self.saved_playlist_view = settings.value("view/savedPlaylist", {}, type=dict)
        self.playback_queue = []
        self.playback_source = None
        self.current_queue_row = -1
        self.current_song = None
        self.selected_artist_id = None
        self.selected_album_id = None
        self.current_artist = None
        self.current_album = None
        self.current_view_cover = None
        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(2, 2, 2, 1)
        outer.setSpacing(2)

        nav = QHBoxLayout()
        nav.setSpacing(3)
        nav.addWidget(QPushButton("⟳", clicked=self.reload_library))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find an artist, e.g. Faith No More")
        self.search.setMaximumWidth(440)
        self.search.setText(settings.value("view/artistFilter", "", type=str))
        self.search.textChanged.connect(self.search_artists)
        self.search.textChanged.connect(self.schedule_view_save)
        nav.addWidget(self.search)
        nav.addStretch()
        self.now_playing_button = QPushButton("Go to Now Playing", clicked=self.go_to_now_playing)
        self.now_playing_button.setEnabled(False)
        nav.addWidget(self.now_playing_button)
        lyrics_button = QPushButton("Lyrics", checkable=True)
        nav.addWidget(lyrics_button)
        nav.addStretch()
        self.server_label = self.caption("Not connected")
        nav.addWidget(self.server_label)
        nav.addWidget(QPushButton("Connect to Navidrome", clicked=self.connect_server))
        outer.addLayout(nav)

        body = QHBoxLayout()
        body.setSpacing(2)
        outer.addLayout(body, 1)
        library = QSplitter(Qt.Orientation.Vertical)
        library.setHandleWidth(1)
        library.setChildrenCollapsible(False)
        upper = QSplitter(Qt.Orientation.Horizontal)
        upper.setHandleWidth(1)
        upper.setChildrenCollapsible(False)

        artist_panel = self.make_panel("Artists")
        self.artist_list = DraggableLibraryList("artist")
        self.artist_list.addItem("Loading music library…")
        self.artist_list.currentRowChanged.connect(self.artist_selected)
        self.artist_list.itemDoubleClicked.connect(self.play_artist_item)
        self.artist_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.artist_list.customContextMenuRequested.connect(self.artist_context_menu)
        artist_panel.layout().addWidget(self.artist_list)

        album_panel = self.make_panel("Albums")
        self.album_list = DraggableLibraryList("album")
        self.album_list.addItem("Select an artist to see albums")
        self.album_list.currentRowChanged.connect(self.album_selected)
        self.album_list.itemDoubleClicked.connect(self.play_album_item)
        self.album_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.album_list.customContextMenuRequested.connect(self.album_context_menu)
        album_panel.layout().addWidget(self.album_list)
        upper.addWidget(artist_panel)
        upper.addWidget(album_panel)
        upper.setSizes([280, 650])

        lower = QSplitter(Qt.Orientation.Horizontal)
        lower.setHandleWidth(1)
        lower.setChildrenCollapsible(False)
        art_panel = self.make_panel("Album art")
        art_panel.layout().addStretch()
        self.large_art = QLabel("♫")
        self.large_art.setObjectName("cover")
        self.large_art.setFixedSize(210, 210)
        self.large_art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.large_art.setScaledContents(True)
        art_panel.layout().addWidget(self.large_art, 0, Qt.AlignmentFlag.AlignHCenter)
        self.album_title = QLabel("Choose an artist")
        self.album_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.album_title.setWordWrap(True)
        art_panel.layout().addWidget(self.album_title)
        self.album_artist = self.caption("Its albums and tracks will appear here")
        self.album_artist.setAlignment(Qt.AlignmentFlag.AlignCenter)
        art_panel.layout().addWidget(self.album_artist)
        art_panel.layout().addStretch()
        lower.addWidget(art_panel)

        songs_panel = self.make_panel("Songs")
        self.song_table = DraggableSongsTable(0, 4)
        self.song_table.setDragEnabled(True)
        self.song_table.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.song_table.cellDoubleClicked.connect(self.play_album_track)
        self.song_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.song_table.customContextMenuRequested.connect(self.song_context_menu)
        self.song_table.setHorizontalHeaderLabels(["#", "Title", "Artist", "Duration"])
        self.song_table.verticalHeader().setVisible(False)
        self.song_table.setShowGrid(False)
        self.song_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.song_table.itemSelectionChanged.connect(self.remember_selected_song)
        self.song_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.song_table.setSortingEnabled(False)
        self.song_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.song_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        songs_panel.layout().addWidget(self.song_table)
        lower.addWidget(songs_panel)
        lower.setSizes([280, 650])
        library.addWidget(upper)
        library.addWidget(lower)
        library.setSizes([330, 330])
        body.addWidget(library, 4)

        playlist_panel = self.make_panel("Playlist")
        self.queue = PlaylistList(self.handle_library_drop)
        self.queue.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.queue.itemDoubleClicked.connect(self.play_playlist_item)
        self.queue.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.queue.customContextMenuRequested.connect(self.playlist_context_menu)
        queue_actions = QHBoxLayout()
        queue_actions.setSpacing(3)
        remove_queue_button = QPushButton("Remove")
        remove_queue_button.clicked.connect(self.remove_selected_queue_items)
        clear_queue_button = QPushButton("Clear")
        clear_queue_button.clicked.connect(self.clear_playlist)
        save_queue_button = QPushButton("Save")
        save_queue_button.clicked.connect(self.save_playlist)
        delete_saved_button = QPushButton("Delete")
        delete_saved_button.setToolTip("Delete the selected saved playlist from Navidrome")
        delete_saved_button.clicked.connect(self.delete_saved_playlist)
        queue_actions.addWidget(remove_queue_button)
        queue_actions.addWidget(clear_queue_button)
        queue_actions.addWidget(save_queue_button)
        queue_actions.addWidget(delete_saved_button)
        playlist_panel.layout().addLayout(queue_actions)
        saved_playlist_row = QHBoxLayout()
        saved_playlist_row.setSpacing(2)
        self.saved_playlist_combo = QComboBox()
        self.saved_playlist_combo.addItem("Saved playlists", None)
        self.saved_playlist_combo.currentIndexChanged.connect(self.load_selected_saved_playlist)
        refresh_saved_button = QPushButton("↻")
        refresh_saved_button.setToolTip("Refresh saved playlists from Navidrome")
        refresh_saved_button.clicked.connect(self.load_saved_playlists)
        play_saved_button = QPushButton("Play saved")
        play_saved_button.clicked.connect(self.play_saved_playlist)
        saved_playlist_row.addWidget(self.saved_playlist_combo, 1)
        saved_playlist_row.addWidget(refresh_saved_button)
        saved_playlist_row.addWidget(play_saved_button)
        playlist_panel.layout().addLayout(saved_playlist_row)
        playlist_panel.layout().addWidget(self.queue, 1)
        playlist_panel.setMinimumWidth(220)
        body.addWidget(playlist_panel, 1)

        player_bar = QFrame()
        player_bar.setObjectName("player")
        player_bar.setFixedHeight(68)
        player_layout = QHBoxLayout(player_bar)
        player_layout.setContentsMargins(3, 2, 3, 2)
        self.now_art = QLabel("♫")
        self.now_art.setObjectName("cover")
        self.now_art.setFixedSize(58, 58)
        self.now_art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.now_art.setScaledContents(True)
        player_layout.addWidget(self.now_art)

        now_playing = QVBoxLayout()
        now_playing.setSpacing(3)
        self.now_title = QLabel("Choose an artist to get started")
        self.now_artist = self.caption("Navidrome music will play here")
        now_playing.addWidget(self.now_title)
        now_playing.addWidget(self.now_artist)
        player_layout.addLayout(now_playing)
        player_layout.addStretch()

        self.previous_button = QPushButton("⏮")
        self.previous_button.setFixedSize(42, 42)
        self.previous_button.clicked.connect(self.play_previous)
        player_layout.addWidget(self.previous_button)
        self.play_button = QPushButton("▶")
        self.play_button.setObjectName("play")
        self.play_button.setFixedSize(42, 42)
        self.play_button.clicked.connect(self.toggle_playback)
        player_layout.addWidget(self.play_button)
        self.next_button = QPushButton("⏭")
        self.next_button.setFixedSize(42, 42)
        self.next_button.clicked.connect(self.play_next)
        player_layout.addWidget(self.next_button)
        self.favorite_button = QPushButton("♡")
        self.favorite_button.setFixedSize(42, 42)
        self.favorite_button.setEnabled(False)
        self.favorite_button.clicked.connect(self.toggle_favorite)
        player_layout.addWidget(self.favorite_button)
        player_layout.addStretch()

        progress = QVBoxLayout()
        progress.setSpacing(3)
        progress_row = QHBoxLayout()
        progress_row.setSpacing(3)
        self.time_label = QLabel("0:00/0:00")
        self.time_label.setObjectName("timer")
        self.time_label.setMinimumWidth(82)
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.progress_slider = QSlider(Qt.Orientation.Horizontal)
        self.progress_slider.setRange(0, 0)
        self.progress_slider.setMinimumWidth(220)
        self.progress_slider.sliderReleased.connect(self.seek_to_position)
        self.progress_slider.sliderMoved.connect(self.update_position)
        progress_row.addWidget(self.time_label)
        progress_row.addWidget(self.progress_slider, 1)
        progress.addLayout(progress_row)
        player_layout.addLayout(progress, 2)
        volume_box = QHBoxLayout()
        volume_box.setSpacing(2)
        volume_icon = QLabel("🔊")
        volume_icon.setToolTip("Volume")
        volume_box.addWidget(volume_icon)
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
        self.volume_slider.setValue(int(settings.value("player/volume", 70)))
        self.volume_slider.setTracking(False)
        self.volume_slider.setFixedWidth(100)
        self.volume_slider.valueChanged.connect(self.set_volume)
        self.player.volume = self.volume_slider.value()
        volume_box.addWidget(self.volume_slider)
        player_layout.addLayout(volume_box)
        outer.addWidget(player_bar)
        self.setCentralWidget(root)
        self.lyrics_panel = LyricsPanel(APP_VERSION, self)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.lyrics_panel)
        lyrics_open = settings.value("view/lyricsOpen", False, type=bool)
        self.lyrics_panel.setVisible(lyrics_open)
        lyrics_button.setChecked(lyrics_open)
        lyrics_button.toggled.connect(self.lyrics_panel.setVisible)
        self.lyrics_panel.toggleViewAction().toggled.connect(lyrics_button.setChecked)
        self.lyrics_panel.visibilityChanged.connect(self.schedule_view_save)
        self.resizeDocks([self.lyrics_panel], [330], Qt.Orientation.Horizontal)
        self.view_splitters = {"library": library, "artists": upper, "songs": lower}
        for name, splitter in self.view_splitters.items():
            state = settings.value(f"view/{name}Splitter")
            if isinstance(state, QByteArray):
                splitter.restoreState(state)
            splitter.splitterMoved.connect(self.schedule_view_save)
        geometry = settings.value("view/geometry")
        self.resize(1320, 820)
        if isinstance(geometry, QByteArray):
            self.restoreGeometry(geometry)
        settings_menu = self.menuBar().addMenu("Settings")
        equalizer_action = settings_menu.addAction("10-band equalizer…")
        equalizer_action.triggered.connect(self.configure_equalizer)
        settings_menu.addSeparator()
        folders_action = settings_menu.addAction("Local music folders…")
        folders_action.triggered.connect(self.configure_local_folders)
        settings_menu.addSeparator()
        settings_menu.addAction("About Tuxedo Music Player…", self.show_about)
        self.append_playlist(settings.value("view/playlistDraft", [], type=list))
        selected_rows = settings.value("view/playlistSelection", [], type=list)
        for row in selected_rows:
            if isinstance(row, int) and 0 <= row < self.queue.count():
                self.queue.item(row).setSelected(True)
        self.queue.itemSelectionChanged.connect(self.schedule_view_save)
        self.queue.model().rowsInserted.connect(self.schedule_view_save)
        self.queue.model().rowsRemoved.connect(self.schedule_view_save)
        self.queue.model().modelReset.connect(self.schedule_view_save)
        self.saved_playlist_combo.currentIndexChanged.connect(self.remember_saved_playlist)
        application = QApplication.instance()
        application.commitDataRequest.connect(self.save_view)
        application.aboutToQuit.connect(self.save_view)
        application.aboutToQuit.connect(self.player.stop)
        QTimer.singleShot(0, self.auto_connect_if_saved)
        QTimer.singleShot(0, self.scan_local_library)

    def show_about(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("About Tuxedo Music Player")
        layout = QVBoxLayout(dialog)
        details = QHBoxLayout()
        icon = self.windowIcon()
        if not icon.isNull():
            logo = QLabel()
            logo.setPixmap(icon.pixmap(64, 64))
            details.addWidget(logo, 0, Qt.AlignmentFlag.AlignTop)
        info = QLabel(
            f"<h3>Tuxedo Music Player</h3><p>Version {APP_VERSION}</p>"
            "<p>This app was created with Codex under the direction of Blakkguard.</p>"
            '<p><a href="https://github.com/blakkguard/tux-music-player">View on GitHub</a></p>'
        )
        info.setTextFormat(Qt.TextFormat.RichText)
        info.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        info.setWordWrap(True)
        info.setOpenExternalLinks(True)
        details.addWidget(info, 1)
        layout.addLayout(details)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.setMinimumWidth(400)
        dialog.exec()

    def schedule_view_save(self, *_):
        self.session_save.start()

    def moveEvent(self, event):
        super().moveEvent(event)
        self.schedule_view_save()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.schedule_view_save()

    def save_view(self, *_):
        settings = self.library_settings
        settings.setValue("view/geometry", self.saveGeometry())
        settings.setValue("view/artistFilter", self.search.text())
        settings.setValue("view/lyricsOpen", not self.lyrics_panel.isHidden())
        settings.setValue("view/savedPlaylist", self.saved_playlist_view)
        for name, splitter in self.view_splitters.items():
            settings.setValue(f"view/{name}Splitter", splitter.saveState())
        settings.setValue("view/playlistDraft", [
            self.queue.item(row).data(Qt.ItemDataRole.UserRole) for row in range(self.queue.count())
        ])
        settings.setValue("view/playlistSelection", [
            self.queue.row(item) for item in self.queue.selectedItems()
        ])
        settings.sync()

    def remember_saved_playlist(self, _index):
        playlist_id = self.saved_playlist_combo.currentData()
        self.saved_playlist_view = {
            "id": playlist_id,
            "server": self.client.base_url,
            "username": self.client.username,
        } if playlist_id else {}
        self.schedule_view_save()

    @staticmethod
    def caption(text):
        label = QLabel(text)
        label.setObjectName("muted")
        return label

    @staticmethod
    def read_local_folders():
        settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
        saved = settings.value("library/localFolders", None)
        if saved is None:
            return [str(Path.home() / "Music")]
        if isinstance(saved, str):
            saved = [saved]
        return [str(Path(folder).expanduser()) for folder in saved if str(folder).strip()]

    def configure_local_folders(self):
        dialog = LocalMusicFoldersDialog(self.local_folders, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.local_folders = dialog.folders()
        QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION).setValue(
            "library/localFolders", self.local_folders
        )
        self.scan_local_library()

    def scan_local_library(self):
        self.local_scan_generation = self.local_scanner.scan(self.local_folders)

    def local_library_loaded(self, generation, songs):
        if generation != self.local_scanner.generation:
            return
        self.local_songs = songs
        self.refresh_artist_list()

    @staticmethod
    def make_panel(title):
        frame = QFrame()
        frame.setObjectName("panel")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        layout.addWidget(QLabel(title, objectName="section"))
        return frame

    def connect_server(self):
        dialog = ServerDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        base = dialog.url.text().strip().rstrip("/")
        if not base:
            return
        self.connect_with_credentials(
            base,
            dialog.user.text().strip(),
            dialog.password.text(),
            dialog.remember_credentials.isChecked(),
        )

    def auto_connect_if_saved(self):
        if keyring is None:
            return
        settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
        base = str(settings.value("server/url", "") or "").strip()
        username = str(settings.value("server/username", "") or "").strip()
        if not base or not username:
            return
        try:
            password = keyring.get_password("TuxDLM Navidrome", username)
        except Exception:
            self.server_label.setText("Saved login unavailable")
            return
        if password is None:
            return
        self.connect_with_credentials(base, username, password, remember=True)

    def connect_with_credentials(self, base, username, password, remember):
        try:
            self.client.configure(base, username, password)
        except ValueError as error:
            QMessageBox.warning(self, "Server connection", str(error))
            return
        QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION).setValue("server/url", base)
        self.pending_credentials = (username, password, remember)
        QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION).setValue(
            "server/username", username
        )
        self.server = True
        self.server_label.setText(self.client.base_url.removesuffix("/rest"))
        self.client.request("ping", self.on_ping)

    def show_request_error(self, message):
        QMessageBox.warning(self, "Navidrome request", message)

    def show_playback_error(self, message):
        QMessageBox.information(self, "Audio playback", message)

    def update_play_button(self, playing):
        self.play_button.setText("Ⅱ" if playing else "▶")
        self.now_playing_button.setEnabled(self.player.process is not None)
        if not playing and not self.player.url:
            self.progress_slider.setRange(0, 0)
            self.time_label.setText("0:00/0:00")
            self.select_playing_track()

    @staticmethod
    def format_time(seconds):
        minutes, seconds = divmod(max(0, int(seconds)), 60)
        return f"{minutes}:{seconds:02d}"

    def update_position(self, seconds):
        self.lyrics_panel.set_position(seconds)
        if not self.progress_slider.isSliderDown():
            self.progress_slider.setValue(seconds)
        self.time_label.setText(
            f"{self.format_time(seconds)}/{self.format_time(self.player.duration)}"
        )

    def seek_to_position(self):
        self.player.seek(self.progress_slider.value())

    def toggle_favorite(self):
        song = getattr(self, "current_song", None)
        if not song or song.get("isLocal") or not self.server:
            return
        is_starred = bool(song.get("starred"))
        method = "unstar" if is_starred else "star"

        def update_favorite(_response):
            song["starred"] = None if is_starred else "yes"
            self.favorite_button.setText("♡" if is_starred else "♥")

        self.client.request(method, update_favorite, {"id": song["id"]})

    def on_ping(self, response):
        pending = getattr(self, "pending_credentials", None)
        if pending:
            username, password, remember = pending
            if keyring is not None:
                try:
                    if remember:
                        keyring.set_password("TuxDLM Navidrome", username, password)
                    elif keyring.get_password("TuxDLM Navidrome", username) is not None:
                        keyring.delete_password("TuxDLM Navidrome", username)
                except Exception as error:
                    QMessageBox.warning(self, "Credential storage", f"Could not update the system keyring: {error}")
            self.pending_credentials = None
        self.server_label.setText("Connected · " + response.get("serverVersion", "Navidrome"))
        self.client.request("getArtists", self.on_artists)
        self.load_saved_playlists()

    def load_saved_playlists(self, *_):
        if self.server:
            self.client.request("getPlaylists", self.show_saved_playlists)

    def show_saved_playlists(self, response):
        playlists = self.as_list(response.get("playlists", {}).get("playlist", []))
        current_id = self.saved_playlist_combo.currentData()
        saved = self.saved_playlist_view
        if current_id is None and saved.get("server") == self.client.base_url and saved.get("username") == self.client.username:
            current_id = saved.get("id")
        self.saved_playlist_combo.blockSignals(True)
        self.saved_playlist_combo.clear()
        self.saved_playlist_combo.addItem("Saved playlists", None)
        selected_index = 0
        for playlist in playlists:
            title = playlist.get("name", "Untitled playlist")
            self.saved_playlist_combo.addItem(title, playlist.get("id"))
            if current_id is not None and playlist.get("id") == current_id:
                selected_index = self.saved_playlist_combo.count() - 1
        self.saved_playlist_combo.setCurrentIndex(selected_index)
        self.saved_playlist_combo.blockSignals(False)

    def load_selected_saved_playlist(self, _index):
        playlist_id = self.saved_playlist_combo.currentData()
        if not playlist_id or not self.server:
            return
        self.client.request(
            "getPlaylist",
            lambda response, selected_id=playlist_id: self.display_saved_playlist(
                selected_id, response
            ),
            {"id": playlist_id},
        )

    def display_saved_playlist(self, playlist_id, response, play=False):
        if playlist_id != self.saved_playlist_combo.currentData():
            return
        playlist = response.get("playlist", {})
        songs = self.as_list(playlist.get("entry", []))
        self.queue.clear()
        self.append_playlist(songs)
        self.loaded_saved_playlist_id = playlist_id
        if play:
            if not songs:
                QMessageBox.information(self, "Play saved playlist", "This playlist has no playable songs.")
                return
            self.start_playback_sequence(songs, source="saved_playlist")

    def play_saved_playlist(self):
        playlist_id = self.saved_playlist_combo.currentData()
        if not playlist_id:
            QMessageBox.information(self, "Play saved playlist", "Choose a saved playlist first.")
            return
        if self.loaded_saved_playlist_id == playlist_id and self.queue.count():
            songs = [
                self.queue.item(index).data(Qt.ItemDataRole.UserRole)
                for index in range(self.queue.count())
            ]
            self.start_playback_sequence(songs, source="saved_playlist")
            return
        self.client.request(
            "getPlaylist",
            lambda response, selected_id=playlist_id: self.display_saved_playlist(
                selected_id, response, play=True
            ),
            {"id": playlist_id},
        )

    def delete_saved_playlist(self):
        playlist_id = self.saved_playlist_combo.currentData()
        if not playlist_id:
            QMessageBox.information(self, "Delete saved playlist", "Choose a saved playlist first.")
            return
        name = self.saved_playlist_combo.currentText()
        choice = QMessageBox.question(
            self, "Delete saved playlist", f"Delete ‘{name}’ from Navidrome?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if choice != QMessageBox.StandardButton.Yes:
            return

        def deleted(_response):
            if self.loaded_saved_playlist_id == playlist_id:
                self.queue.clear()
                self.loaded_saved_playlist_id = None
            self.load_saved_playlists()

        self.client.request("deletePlaylist", deleted, {"id": playlist_id})

    def set_volume(self, value):
        self.player.set_volume(value)
        QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION).setValue("player/volume", value)

    def configure_equalizer(self):
        dialog = EqualizerDialog(self.eq_preset, self.eq_gains, self.apply_equalizer, self)
        dialog.exec()

    def apply_equalizer(self, preset, gains):
        self.eq_preset = preset
        self.eq_gains = list(gains)
        settings = QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)
        settings.setValue("player/equalizerPreset", preset)
        settings.setValue("player/equalizerGains", self.eq_gains)
        self.player.set_equalizer(self.eq_gains)

    def on_artists(self, response):
        groups = self.as_list(response.get("artists", {}).get("index", []))
        artists = []
        for group in groups:
            artists.extend(self.as_list(group.get("artist", [])))
        artists.sort(key=lambda artist: artist.get("name", "").casefold())
        self.remote_artists = artists
        self.refresh_artist_list()

    def refresh_artist_list(self):
        merged = {}
        for artist in self.remote_artists:
            name = artist.get("name", "Unknown artist")
            key = name.casefold()
            entry = dict(artist)
            entry["_localSongs"] = []
            merged[key] = entry
        for song in self.local_songs:
            name = song.get("_libraryArtist") or song.get("artist") or "Unknown Artist"
            key = name.casefold()
            if key not in merged:
                merged[key] = {"id": None, "name": name, "coverArt": None, "_localSongs": []}
            merged[key]["_localSongs"].append(song)

        self.artist_list.blockSignals(True)
        self.artist_list.clear()
        self.selected_artist_key = None
        self.selected_artist_id = None
        self.selected_album_id = None
        self.current_artist = None
        self.current_album = None
        self.songs = []
        self.clear_song_table()
        self.album_list.clear()
        artists = sorted(merged.values(), key=lambda artist: artist["name"].casefold())
        if not artists:
            self.artist_list.addItem("No local or server artists found")
        for artist in artists:
            item = QListWidgetItem(artist.get("name", "Unknown artist"))
            item.setData(Qt.ItemDataRole.UserRole, artist)
            self.artist_list.addItem(item)
        self.artist_list.setCurrentRow(-1)
        self.artist_list.blockSignals(False)
        self.search_artists(keep_last_artist=True)

    def search_artists(self, *_, keep_last_artist=False):
        text = self.search.text().strip().casefold()
        exact_matches = []
        visible_rows = []
        last_artist_row = None
        for row in range(self.artist_list.count()):
            item = self.artist_list.item(row)
            visible = not text or text in item.text().casefold()
            item.setHidden(not visible)
            if visible:
                visible_rows.append(row)
                if keep_last_artist and item.text().casefold() == self.last_artist_key:
                    last_artist_row = row
            if visible and text and text == item.text().casefold():
                exact_matches.append(row)
        target_rows = (
            [last_artist_row] if last_artist_row is not None
            else exact_matches or (visible_rows[:1] if text else [])
        )
        if keep_last_artist and self.last_artist_key and last_artist_row is None:
            target_rows = []
        if text and not visible_rows:
            self.clear_artist_view()
            self.artist_list.setCurrentRow(-1)
            return
        if target_rows and self.artist_list.currentRow() != target_rows[0]:
            self.artist_list.setCurrentRow(target_rows[0])

    def clear_artist_view(self):
        self.selected_artist_id = None
        self.selected_artist_key = None
        self.selected_album_id = None
        self.current_artist = None
        self.current_album = None
        self.current_view_cover = None
        self.album_list.clear()
        self.clear_song_table()
        self.songs = []
        self.album_title.setText("No artist found")
        self.album_artist.setText("")
        self.large_art.setPixmap(QPixmap())
        self.large_art.setText("♫")

    def reload_library(self, *_):
        if self.server:
            self.client.request("getArtists", self.on_artists)
            self.load_saved_playlists()

    def artist_selected(self, row, *, target_song=None):
        if row < 0 or row >= self.artist_list.count():
            return
        artist = self.artist_list.item(row).data(Qt.ItemDataRole.UserRole)
        if not artist:
            return
        self.selected_artist_id = artist.get("id")
        self.selected_artist_key = artist.get("name", "").casefold()
        if self.selected_artist_key != self.last_artist_key:
            self.last_artist_key = self.selected_artist_key
            self.last_album_id = ""
            self.remember_song_id("")
            self.library_settings.setValue("library/lastArtist", self.last_artist_key)
            self.library_settings.remove("library/lastAlbum")
            self.schedule_view_save()
        self.current_artist = artist
        self.current_album = None
        self.album_list.clear()
        self.clear_song_table()
        self.songs = []
        self.selected_album_id = None
        self.album_title.setText(artist.get("name", ""))
        self.album_artist.setText("Loading albums…")
        self.large_art.setPixmap(QPixmap())
        self.large_art.setText("♫")
        self.current_view_cover = artist.get("coverArt")
        if artist.get("coverArt"):
            self.request_cover(artist["coverArt"])
        if artist.get("id") and self.server:
            self.client.request(
                "getArtist",
                lambda result: self.show_artist(artist, result, target_song=target_song),
                {"id": artist["id"]},
            )
        else:
            self.show_artist(artist, {"artist": {"album": []}}, target_song=target_song)

    def show_artist(self, artist, response, *, target_song=None):
        if artist is not self.current_artist:
            return
        data = response.get("artist", {})
        remote_albums = [dict(album) for album in self.as_list(data.get("album", []))]
        local_groups = {}
        for song in artist.get("_localSongs", []):
            local_groups.setdefault(song.get("albumId"), []).append(song)
        albums = remote_albums
        for group_songs in local_groups.values():
            album_name = group_songs[0].get("album", "Unknown Album")
            match = next(
                (album for album in remote_albums
                 if album.get("name", "").casefold() == album_name.casefold()),
                None,
            )
            if match:
                match.setdefault("_localSongs", []).extend(group_songs)
            else:
                albums.append({
                    "id": group_songs[0].get("albumId"), "name": album_name,
                    "artist": artist.get("name", ""), "coverArt": None,
                    "_localSongs": group_songs, "_localOnly": True,
                })
        self.album_list.clear()
        last_album_row = None
        for row, album in enumerate(albums):
            item = QListWidgetItem(album.get("name", "Unknown album"))
            item.setData(Qt.ItemDataRole.UserRole, album)
            self.album_list.addItem(item)
            if self.last_album_id and str(album.get("id") or "") == self.last_album_id:
                last_album_row = row
        if target_song:
            if self.reveal_song_album(target_song, allow_name_match=True):
                return
            self.statusBar().showMessage("The current song’s album is unavailable in the library.", 5000)
        if last_album_row is not None:
            self.album_list.setCurrentRow(last_album_row)
            return
        self.album_list.setCurrentRow(-1)
        self.album_artist.setText(f"{len(albums)} albums · loading tracks…")

        def finish_tracks(server_songs):
            all_songs = self.order_artist_tracks(server_songs + artist.get("_localSongs", []))
            self.show_artist_tracks(artist, len(albums), all_songs)

        if artist.get("id") and self.server:
            self.fetch_artist_tracks(artist, remote_albums, finish_tracks)
        else:
            finish_tracks([])

    def fetch_artist_tracks(self, artist, albums, callback):
        if not albums:
            self.client.request(
                "search3",
                lambda response: callback(self.artist_search_songs(artist, response)),
                {"query": artist.get("name", ""), "artistCount": 0, "albumCount": 0, "songCount": 500},
            )
            return

        state = {"pending": len(albums), "songs": []}
        for album in albums:
            self.client.request(
                "getAlbum",
                lambda response, selected=album: self.collect_album_songs(selected, response, state, callback),
                {"id": album["id"]},
            )

    def collect_album_songs(self, album, response, state, callback):
        tracks = self.as_list(response.get("album", {}).get("song", []))
        tracks.sort(key=lambda song: (self.number(song.get("discNumber"), 1), self.number(song.get("track"), 0)))
        album_year = self.number(album.get("year"), None)
        for song in tracks:
            song["_albumYear"] = album_year if album_year is not None else self.number(song.get("year"), 9999)
            song["_albumName"] = album.get("name", "")
            state["songs"].append(song)
        state["pending"] -= 1
        if state["pending"] == 0:
            songs = self.order_artist_tracks(state["songs"])
            callback(songs)

    def artist_search_songs(self, artist, response):
        found = self.as_list(response.get("searchResult3", {}).get("song", []))
        songs = [song for song in found if song.get("artist", "").casefold() == artist.get("name", "").casefold()]
        return self.order_artist_tracks(songs)

    def order_artist_tracks(self, songs):
        return sorted(songs, key=lambda song: (
            self.number(song.get("_albumYear", song.get("year")), 9999),
            song.get("_albumName", song.get("album", "")).casefold(),
            self.number(song.get("discNumber"), 1),
            self.number(song.get("track"), 0),
        ))

    @staticmethod
    def number(value, default):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def as_list(value):
        if value is None:
            return []
        return value if isinstance(value, list) else [value]

    def show_artist_tracks(self, artist, album_count, songs):
        if artist is not self.current_artist:
            return
        if self.selected_album_id is not None:
            return
        self.songs = songs
        self.fill_song_table(songs)
        if album_count:
            self.album_artist.setText(f"{album_count} albums · {len(songs)} tracks")
        else:
            self.album_artist.setText(f"{len(songs)} tracks · no album")

    def play_artist_item(self, item):
        artist = item.data(Qt.ItemDataRole.UserRole)
        if not artist:
            return
        if not artist.get("id") or not self.server:
            songs = self.order_artist_tracks(artist.get("_localSongs", []))
            self.start_playback_sequence(songs, source="library")
            return
        self.client.request(
            "getArtist",
            lambda response, selected=artist: self.fetch_artist_tracks(
                selected, self.as_list(response.get("artist", {}).get("album", [])),
                lambda songs: self.start_playback_sequence(
                    self.order_artist_tracks(songs + selected.get("_localSongs", [])),
                    source="library",
                ),
            ),
            {"id": artist["id"]},
        )

    @staticmethod
    def add_context_action(menu, label, callback):
        action = menu.addAction(label)
        action.triggered.connect(lambda _checked=False: callback())
        return action

    def add_playback_context_actions(self, menu):
        menu.addSeparator()
        controls = menu.addMenu("Playback")
        pause_label = "Resume" if self.player.paused else "Pause"
        self.add_context_action(controls, pause_label, self.toggle_playback)
        self.add_context_action(controls, "Previous", self.play_previous)
        self.add_context_action(controls, "Next", self.play_next)
        self.add_context_action(controls, "Stop", self.player.stop)

    def artist_context_menu(self, position):
        item = self.artist_list.itemAt(position)
        artist = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not artist:
            return
        self.artist_list.setCurrentItem(item)
        menu = QMenu(self)
        self.add_context_action(menu, "Play", lambda: self.play_artist_item(item))
        self.add_context_action(
            menu, "Append to Current Playlist", lambda: self.append_artist_to_playlist(artist)
        )
        self.add_playback_context_actions(menu)
        menu.exec(self.artist_list.mapToGlobal(position))

    def album_context_menu(self, position):
        item = self.album_list.itemAt(position)
        album = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not album:
            return
        self.album_list.setCurrentItem(item)
        menu = QMenu(self)
        self.add_context_action(menu, "Play", lambda: self.play_album_item(item))
        self.add_context_action(
            menu, "Append to Current Playlist", lambda: self.append_album_to_playlist(album)
        )
        self.add_playback_context_actions(menu)
        menu.exec(self.album_list.mapToGlobal(position))

    def song_context_menu(self, position):
        cell = self.song_table.itemAt(position)
        if cell is None:
            return
        row = cell.row()
        self.song_table.setCurrentCell(row, cell.column())
        song = self.song_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if not song:
            return
        menu = QMenu(self)
        self.add_context_action(menu, "Play", lambda: self.play_song(song))
        self.add_context_action(
            menu, "Append to Current Playlist", lambda: self.append_playlist([song])
        )
        self.add_playback_context_actions(menu)
        menu.exec(self.song_table.mapToGlobal(position))

    def playlist_context_menu(self, position):
        item = self.queue.itemAt(position)
        if item and item not in self.queue.selectedItems():
            self.queue.setCurrentItem(item)
        menu = QMenu(self)
        if item:
            self.add_context_action(menu, "Play from here", lambda: self.play_playlist_item(item))
            self.add_context_action(menu, "Remove from Playlist", self.remove_selected_queue_items)
            menu.addSeparator()
        else:
            self.add_context_action(menu, "Clear Playlist", self.clear_playlist)
            menu.addSeparator()
        controls = menu.addMenu("Playback")
        pause_label = "Resume" if self.player.paused else "Pause"
        self.add_context_action(controls, pause_label, self.toggle_playback)
        self.add_context_action(controls, "Previous", self.play_previous)
        self.add_context_action(controls, "Next", self.play_next)
        self.add_context_action(controls, "Stop", self.player.stop)
        menu.exec(self.queue.mapToGlobal(position))

    def append_artist_to_playlist(self, artist):
        if not artist.get("id") or not self.server:
            self.append_playlist(self.order_artist_tracks(artist.get("_localSongs", [])))
            return
        self.client.request(
            "getArtist",
            lambda response, selected=artist: self.fetch_artist_tracks(
                selected, self.as_list(response.get("artist", {}).get("album", [])),
                lambda songs: self.append_playlist(
                    self.order_artist_tracks(songs + selected.get("_localSongs", []))
                ),
            ),
            {"id": artist["id"]},
        )

    def append_album_to_playlist(self, album):
        if album.get("_localOnly"):
            self.append_playlist(album.get("_localSongs", []))
        elif album.get("id") and self.server:
            self.client.request(
                "getAlbum",
                lambda response, selected=album: self.finish_album_play(
                    selected, response, append=True
                ),
                {"id": album["id"]},
            )

    def play_album_item(self, item):
        album = item.data(Qt.ItemDataRole.UserRole)
        if album:
            self.album_list.setCurrentItem(item)
            if album.get("_localOnly"):
                self.finish_album_play(album, {"album": {"song": []}})
                return
            self.client.request(
                "getAlbum",
                lambda response, selected=album: self.finish_album_play(selected, response),
                {"id": album["id"]},
            )

    def finish_album_play(self, album, response, append=False):
        songs = self.as_list(response.get("album", {}).get("song", [])) + album.get("_localSongs", [])
        songs.sort(key=lambda song: (self.number(song.get("discNumber"), 1), self.number(song.get("track"), 0)))
        if append:
            self.append_playlist(songs)
        else:
            self.start_playback_sequence(songs, source="library")

    def handle_library_drop(self, payload):
        for entry in payload:
            item = entry.get("item", {})
            if entry.get("kind") == "song":
                self.append_playlist([item])
            elif entry.get("kind") == "album":
                if item.get("_localOnly"):
                    self.append_playlist(item.get("_localSongs", []))
                elif item.get("id") and self.server:
                    self.client.request(
                        "getAlbum",
                        lambda result, selected=item: self.finish_album_play(selected, result, append=True),
                        {"id": item["id"]},
                    )
            elif entry.get("kind") == "artist":
                if item.get("id") and self.server:
                    self.client.request(
                        "getArtist",
                        lambda response, selected=item: self.fetch_artist_tracks(
                            selected, self.as_list(response.get("artist", {}).get("album", [])),
                            lambda songs: self.append_playlist(songs + selected.get("_localSongs", [])),
                        ),
                        {"id": item["id"]},
                    )
                else:
                    self.append_playlist(item.get("_localSongs", []))

    def append_playlist(self, songs):
        for song in songs:
            row = QListWidgetItem(f"{song.get('title', 'Unknown title')}  —  {song.get('artist', '')}")
            row.setData(Qt.ItemDataRole.UserRole, song)
            self.queue.addItem(row)

    def play_playlist_item(self, item):
        self.playback_queue = [
            self.queue.item(index).data(Qt.ItemDataRole.UserRole)
            for index in range(self.queue.count())
        ]
        self.start_playback_sequence(
            self.playback_queue, start=self.queue.row(item), source="playlist"
        )

    def start_playback_sequence(self, songs, start=0, source="library"):
        self.playback_queue = list(songs)
        self.playback_source = source
        if self.playback_queue and 0 <= start < len(self.playback_queue):
            self.play_queue_row(start)

    def play_album_track(self, row, column):
        if row < 0 or row >= len(self.songs):
            return
        self.play_song(self.songs[row])

    def play_song(self, selected):
        album_id = selected.get("albumId")
        album_name = selected.get("album", "")
        if album_id:
            album_songs = [song for song in self.songs if song.get("albumId") == album_id]
        else:
            album_songs = [song for song in self.songs if song.get("album", "") == album_name]
        album_songs.sort(key=lambda song: (
            self.number(song.get("discNumber"), 1), self.number(song.get("track"), 0)
        ))
        selected_index = next(
            (index for index, song in enumerate(album_songs) if song.get("id") == selected.get("id")),
            0,
        )
        self.start_playback_sequence(album_songs[selected_index:], source="library")

    def save_playlist(self):
        songs = [self.queue.item(row).data(Qt.ItemDataRole.UserRole) for row in range(self.queue.count())]
        songs = [song for song in songs if song]
        if not songs:
            QMessageBox.information(self, "Save playlist", "Add some songs to the playlist first.")
            return
        if any(song.get("isLocal") for song in songs):
            QMessageBox.information(
                self, "Save playlist",
                "Navidrome playlists can only contain songs from the server. Remove local songs first.",
            )
            return
        if not self.server:
            QMessageBox.information(self, "Save playlist", "Connect to Navidrome before saving this playlist.")
            return
        name, accepted = QInputDialog.getText(self, "Save playlist", "Playlist name:")
        if not accepted or not name.strip():
            return
        self.client.create_playlist(
            name.strip(), [song["id"] for song in songs],
            lambda response: self.playlist_saved(name.strip()),
        )

    def playlist_saved(self, name):
        QMessageBox.information(self, "Playlist saved", f"Saved ‘{name}’ to Navidrome.")
        self.load_saved_playlists()

    def play_queue_row(self, row, *, autoplay=True, paused=False):
        if row < 0 or row >= len(self.playback_queue):
            return
        song = self.playback_queue[row]
        if song and (song.get("isLocal") or self.server):
            self.current_queue_row = row
            self.start_song(song, autoplay=autoplay, paused=paused)

    def start_song(self, song, *, autoplay=True, paused=False):
        self.current_song = song
        self.now_title.setText(song.get("title", "Unknown title"))
        self.now_artist.setText(song.get("artist", ""))
        duration = self.number(song.get("duration"), 0)
        self.lyrics_panel.set_track(
            str(song.get("title") or "").strip(), str(song.get("artist") or "").strip(),
            str(song.get("album") or song.get("_albumName") or "").strip(), duration,
        )
        self.progress_slider.setRange(0, duration)
        self.time_label.setText(f"0:00/{self.format_time(duration)}")
        self.favorite_button.setText("♥" if song.get("starred") else "♡")
        self.favorite_button.setEnabled(not song.get("isLocal"))
        if song.get("coverArt"):
            self.request_cover(song["coverArt"])
        else:
            self.now_art.setPixmap(QPixmap())
            self.now_art.setText("♫")
        if autoplay:
            source = song["path"] if song.get("isLocal") else self.client.stream_url(song["id"])
            self.player.play(source, duration)
            if paused:
                self.player.toggle()
            self.select_playing_track()

    def toggle_playback(self):
        if not self.player.process or self.player.process.poll() is not None:
            self.play_queue_row(max(0, self.current_queue_row))
            return
        self.player.toggle()

    def go_to_now_playing(self):
        song = self.current_song
        if not song or self.player.process is None:
            return
        if self.reveal_song_album(song):
            return

        album_id = song.get("albumId")
        if song.get("isLocal") or not album_id or not self.server:
            self.reveal_song_artist(song)
            return

        artist_before, album_before = self.current_artist, self.current_album
        search_before = self.search.text()

        def open_album(response):
            if (self.player.process is not None and self.current_song is song
                    and self.current_artist is artist_before
                    and self.current_album is album_before and self.search.text() == search_before):
                self.reveal_song_artist(song, response.get("album", {}))

        self.client.request("getAlbum", open_album, {"id": album_id})

    def reveal_song_artist(self, song, album=None):
        album = album or {}
        artist_id = album.get("artistId") or song.get("artistId")
        artist_name = (
            album.get("artist") or song.get("_libraryArtist") or song.get("albumArtist")
            or song.get("artist") or ""
        ).casefold()
        name_match = None
        id_match = None
        for row in range(self.artist_list.count()):
            item = self.artist_list.item(row)
            artist = item.data(Qt.ItemDataRole.UserRole)
            if artist and artist_id and artist.get("id") == artist_id:
                id_match = item
                break
            if artist and item.text().casefold() == artist_name:
                name_match = item
        item = id_match or name_match
        if item is None:
            self.statusBar().showMessage("The current song’s artist is unavailable in the library.", 5000)
            return
        if item.isHidden():
            self.search.clear()
        with QSignalBlocker(self.artist_list):
            self.artist_list.setCurrentItem(item)
        self.artist_list.scrollToItem(item)
        self.artist_selected(self.artist_list.row(item), target_song=song)

    def reveal_song_album(self, song, *, allow_name_match=False):
        album_id = song.get("albumId")
        album_name = (song.get("album") or song.get("_albumName") or "").casefold()
        for row in range(self.album_list.count()):
            item = self.album_list.item(row)
            album = item.data(Qt.ItemDataRole.UserRole)
            if not album:
                continue
            matches_id = album_id and album_id == album.get("id")
            merged_local_album = song.get("isLocal") and any(
                track.get("id") == song.get("id") for track in album.get("_localSongs", [])
            )
            matches_name = allow_name_match and not album_id and album_name == item.text().casefold()
            if matches_id or merged_local_album or matches_name:
                artist_item = self.artist_list.currentItem()
                if artist_item is not None:
                    self.artist_list.scrollToItem(artist_item)
                if item is self.album_list.currentItem():
                    self.select_song_id(str(song.get("id") or ""))
                else:
                    self.album_list.setCurrentItem(item)
                self.album_list.scrollToItem(item)
                return True
        return False

    def play_next(self):
        next_row = 0 if self.current_song is None else self.current_queue_row + 1
        if next_row < len(self.playback_queue):
            self.play_queue_row(next_row)
        else:
            self.player.stop()

    def play_previous(self):
        if self.current_song is None and self.playback_queue:
            self.play_queue_row(0)
            return
        if self.player.position > 3:
            self.player.seek(0)
            return
        self.play_queue_row(max(0, self.current_queue_row - 1))

    def closeEvent(self, event):
        self.session_save.stop()
        self.save_view()
        self.player.stop()
        super().closeEvent(event)

    def album_selected(self, row):
        if row < 0 or row >= self.album_list.count():
            return
        album = self.album_list.item(row).data(Qt.ItemDataRole.UserRole)
        if not album:
            return
        self.current_album = album
        self.selected_album_id = album.get("id")
        album_id = str(self.selected_album_id or "")
        if album_id != self.last_album_id:
            self.last_album_id = album_id
            self.remember_song_id("")
            self.library_settings.setValue("library/lastAlbum", album_id)
            self.schedule_view_save()
        self.album_title.setText(album.get("name", ""))
        self.album_artist.setText(album.get("artist", ""))
        self.current_view_cover = album.get("coverArt")
        if not self.current_view_cover:
            self.large_art.setPixmap(QPixmap())
            self.large_art.setText("♫")
        if album.get("_localOnly"):
            self.show_album(album, {"album": {"song": []}})
        elif album.get("id") and self.server:
            self.client.request(
                "getAlbum",
                lambda response, selected=album: self.show_album(selected, response),
                {"id": album["id"]},
            )

    def show_album(self, album, response):
        if album is not self.current_album:
            return
        data = response.get("album", {})
        self.songs = self.as_list(data.get("song", [])) + album.get("_localSongs", [])
        self.songs.sort(key=lambda song: (
            self.number(song.get("discNumber"), 1), self.number(song.get("track"), 0),
            song.get("title", "").casefold(),
        ))
        self.fill_song_table(self.songs)
        if album.get("coverArt"):
            self.request_cover(album["coverArt"])

    def fill_song_table(self, songs):
        with QSignalBlocker(self.song_table):
            self.song_table.selectionModel().clear()
            self.song_table.setRowCount(len(songs))
            for row, song in enumerate(songs):
                duration = song.get("duration", "")
                duration_text = self.format_time(duration) if isinstance(duration, int) else str(duration)
                for col, value in enumerate((str(row + 1), song.get("title", ""), song.get("artist", ""), duration_text)):
                    item = QTableWidgetItem(value)
                    item.setData(Qt.ItemDataRole.UserRole, song)
                    self.song_table.setItem(row, col, item)
            self.select_song_id(self.last_song_id)
        if self.player.process is not None:
            self.select_playing_track()

    def clear_song_table(self):
        with QSignalBlocker(self.song_table):
            self.song_table.setRowCount(0)

    def remember_selected_song(self):
        selected_rows = self.song_table.selectionModel().selectedRows()
        selected_item = self.song_table.item(selected_rows[0].row(), 0) if selected_rows else None
        song = selected_item.data(Qt.ItemDataRole.UserRole) if selected_item else None
        self.remember_song_id(str(song.get("id") or "") if song else "")

    def remember_song_id(self, song_id):
        self.last_song_id = song_id
        self.library_settings.setValue("library/lastSong", song_id)
        self.schedule_view_save()

    def select_playing_track(self):
        active_song = self.current_song if self.player.process is not None else None
        if active_song and self.select_song_id(str(active_song.get("id") or "")):
            return
        with QSignalBlocker(self.song_table):
            self.song_table.selectionModel().clear()

    def select_song_id(self, song_id):
        if song_id:
            for row, song in enumerate(self.songs):
                if str(song.get("id") or "") == song_id:
                    flags = QItemSelectionModel.SelectionFlag
                    self.song_table.setCurrentCell(row, 0, flags.ClearAndSelect | flags.Rows)
                    return True
        return False

    def request_cover(self, cover_id):
        self.client.get_cover_art(
            cover_id,
            lambda image_data, requested_id=cover_id: self.set_cover(requested_id, image_data),
        )

    def set_cover(self, cover_id, image_data):
        pixmap = QPixmap()
        pixmap.loadFromData(image_data)
        if pixmap.isNull():
            return
        if cover_id == self.current_view_cover:
            self.large_art.setPixmap(pixmap)
        if self.current_song and cover_id == self.current_song.get("coverArt"):
            self.now_art.setPixmap(pixmap.scaled(
                self.now_art.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))

    def clear_playlist(self):
        self.queue.clear()
        self.loaded_saved_playlist_id = None

    def remove_selected_queue_items(self):
        rows = sorted({self.queue.row(item) for item in self.queue.selectedItems()}, reverse=True)
        if not rows:
            return
        for row in rows:
            self.queue.takeItem(row)
        if not self.queue.count():
            self.loaded_saved_playlist_id = None

def main():
    app = QApplication(sys.argv)
    app.setApplicationName(SETTINGS_APPLICATION)
    app.setApplicationVersion(APP_VERSION)
    app.setApplicationDisplayName("Tuxedo Music Player")
    desktop_file = os.environ.get("FLATPAK_ID", "tux-music-player")
    app.setDesktopFileName(desktop_file)
    app.setOrganizationName(SETTINGS_ORGANIZATION)
    icon_paths = (
        Path("/usr/share/icons/hicolor/scalable/apps/tux-music-player.svg"),
        Path(__file__).resolve().parent / "packaging" / "tux-music-player.svg",
    )
    icon_path = next((path for path in icon_paths if path.is_file()), None)
    if icon_path:
        app.setWindowIcon(QIcon(str(icon_path)))
    else:
        app.setWindowIcon(QIcon.fromTheme(desktop_file))
    breeze_style = next(
        (key for key in QStyleFactory.keys() if key.casefold() == "breeze"),
        None,
    )
    if breeze_style:
        app.setStyle(breeze_style)
    app.setStyleSheet(STYLE)
    window = MusicWindow()
    if __package__:
        from .mpris import MprisService
    else:
        from mpris import MprisService
    media_service = MprisService(window, desktop_file)
    window.show()
    try:
        return app.exec()
    finally:
        media_service.close()


if __name__ == "__main__":
    raise SystemExit(main())
