"""Subsonic/OpenSubsonic connection and request handling."""

import hashlib
import json
import secrets
import urllib.parse

from PyQt6.QtCore import QObject, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest


class SubsonicClient(QObject):
    request_failed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.network = QNetworkAccessManager(self)
        self.base_url = ""
        self.username = ""
        self.token = ""
        self.salt = ""

    def configure(self, server_url, username, password):
        base_url = server_url.strip().rstrip("/")
        if "://" in base_url and not base_url.startswith(("http://", "https://")):
            raise ValueError("Use an HTTP or HTTPS server address.")
        if not base_url.startswith(("http://", "https://")):
            base_url = "http://" + base_url
        if not base_url.endswith("/rest"):
            base_url += "/rest"

        parsed_url = QUrl(base_url)
        if parsed_url.scheme() not in ("http", "https") or not parsed_url.isValid() or not parsed_url.host():
            raise ValueError("Enter a valid server address, including its host and port.")

        self.base_url = base_url
        self.username = username.strip()
        self.salt = secrets.token_hex(6)
        self.token = hashlib.md5((password + self.salt).encode("utf-8")).hexdigest()
        return parsed_url.host()

    def request(self, method, callback, params=None):
        query_params = list({
            "u": self.username,
            "t": self.token,
            "s": self.salt,
            "v": "1.16.1",
            "c": "Music",
            "f": "json",
        }.items())
        if isinstance(params, dict):
            query_params.extend(params.items())
        else:
            query_params.extend(params or [])
        query = urllib.parse.urlencode(query_params)
        url = QUrl(f"{self.base_url}/{method}.view?{query}")
        request = QNetworkRequest(url)
        request.setTransferTimeout(15000)
        reply = self.network.get(request)
        reply.finished.connect(lambda: self._finish_json(reply, callback))

    def get_cover_art(self, cover_id, callback):
        query = urllib.parse.urlencode({
            "id": cover_id,
            "u": self.username,
            "t": self.token,
            "s": self.salt,
            "v": "1.16.1",
            "c": "Music",
            "size": 500,
        })
        url = QUrl(f"{self.base_url}/getCoverArt.view?{query}")
        request = QNetworkRequest(url)
        request.setTransferTimeout(15000)
        reply = self.network.get(request)
        reply.finished.connect(lambda: self._finish_cover(reply, callback))

    def stream_url(self, song_id):
        query = urllib.parse.urlencode({
            "id": song_id,
            "u": self.username,
            "t": self.token,
            "s": self.salt,
            "v": "1.16.1",
            "c": "Music",
        })
        return f"{self.base_url}/stream.view?{query}"

    def create_playlist(self, name, song_ids, callback):
        params = [("name", name)]
        params.extend(("songId", song_id) for song_id in song_ids)
        self.request("createPlaylist", callback, params)

    def _finish_json(self, reply, callback):
        try:
            body = bytes(reply.readAll())
            payload = None
            if body:
                try:
                    payload = json.loads(body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    pass

            if reply.error() != QNetworkReply.NetworkError.NoError:
                status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                response = (payload or {}).get("subsonic-response", {})
                if response.get("status") != "ok":
                    error = response.get("error", {})
                    message = error.get("message")
                    if message:
                        code = error.get("code")
                        prefix = f"Subsonic error {code}: " if code is not None else "Subsonic error: "
                        http_detail = f" (HTTP {status})" if status is not None else ""
                        raise RuntimeError(f"{prefix}{message}{http_detail}")

                server_message = (payload or {}).get("message")
                if server_message:
                    http_detail = f"HTTP {status}: " if status is not None else ""
                    raise RuntimeError(f"{http_detail}{server_message}")

                safe_url = QUrl(reply.url())
                safe_url.setQuery("")
                safe_url.setFragment("")
                detail = f"HTTP {status}: " if status is not None else ""
                network_error = reply.error()
                raise RuntimeError(
                    f"{detail}{reply.errorString()} ({network_error}; {safe_url.toString()})"
                )
            if payload is None:
                raise RuntimeError("The server returned an empty or invalid JSON response.")
            response = payload.get("subsonic-response", {})
            if response.get("status") != "ok":
                error = response.get("error", {})
                message = error.get("message", "The server rejected the request.")
                code = error.get("code")
                if code is not None:
                    message = f"Subsonic error {code}: {message}"
                raise RuntimeError(message)
            callback(response)
        except Exception as error:
            self.request_failed.emit(str(error))
        finally:
            reply.deleteLater()

    def _finish_cover(self, reply, callback):
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                raise RuntimeError(reply.errorString())
            callback(bytes(reply.readAll()))
        except Exception as error:
            self.request_failed.emit(str(error))
        finally:
            reply.deleteLater()
