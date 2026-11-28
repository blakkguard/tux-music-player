"""Library and playlist widgets with artist/album drag-and-drop support."""

import json

from PyQt6.QtCore import Qt, QMimeData
from PyQt6.QtWidgets import QListWidget, QTableWidget


LIBRARY_MIME_TYPE = "application/x-music-library-items"


class DraggableLibraryList(QListWidget):
    def __init__(self, item_kind, parent=None):
        super().__init__(parent)
        self.item_kind = item_kind
        self.setDragEnabled(True)
        self.setDragDropMode(QListWidget.DragDropMode.DragOnly)

    def mimeData(self, items):
        mime_data = QMimeData()
        entries = []
        for item in items:
            value = item.data(Qt.ItemDataRole.UserRole)
            if value:
                entries.append({"kind": self.item_kind, "item": value})
        mime_data.setData(LIBRARY_MIME_TYPE, json.dumps(entries).encode("utf-8"))
        return mime_data


class DraggableSongsTable(QTableWidget):
    def mimeData(self, items):
        mime_data = QMimeData()
        entries = []
        seen_rows = set()
        for item in items:
            row = item.row()
            if row in seen_rows:
                continue
            seen_rows.add(row)
            song = self.item(row, 0).data(Qt.ItemDataRole.UserRole)
            if song:
                entries.append({"kind": "song", "item": song})
        mime_data.setData(LIBRARY_MIME_TYPE, json.dumps(entries).encode("utf-8"))
        return mime_data


class PlaylistList(QListWidget):
    def __init__(self, drop_handler, parent=None):
        super().__init__(parent)
        self.drop_handler = drop_handler
        self.setAcceptDrops(True)
        self.setDragDropMode(QListWidget.DragDropMode.DropOnly)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(LIBRARY_MIME_TYPE):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        if not event.mimeData().hasFormat(LIBRARY_MIME_TYPE):
            event.ignore()
            return
        try:
            entries = json.loads(bytes(event.mimeData().data(LIBRARY_MIME_TYPE)).decode("utf-8"))
            self.drop_handler(entries)
            event.acceptProposedAction()
        except (TypeError, ValueError):
            event.ignore()
