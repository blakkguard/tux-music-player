"""Small ffplay-backed streaming controller for Linux desktops."""

import os
import shutil
import signal
import subprocess

from PyQt6.QtCore import QObject, QTimer, pyqtSignal


class FFplayController(QObject):
    playback_finished = pyqtSignal()
    playback_state_changed = pyqtSignal(bool)
    playback_error = pyqtSignal(str)
    position_changed = pyqtSignal(int)
    seeked = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = None
        self.paused = False
        self.url = ""
        self.duration = 0
        self.position = 0
        self.volume = 70
        self.equalizer_gains = [0] * 10
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)

    def play(self, url, duration=0, start_seconds=0):
        self._stop_process()
        self.url = url
        self.duration = max(0, int(duration or 0))
        self.position = max(0, int(start_seconds or 0))
        self._start_process()

    def set_volume(self, volume):
        volume = max(0, min(100, int(volume)))
        if volume == self.volume:
            return
        self.volume = volume
        if not self.process or self.process.poll() is not None:
            return
        url, duration, position = self.url, self.duration, self.position
        was_paused = self.paused
        self.play(url, duration, position)
        if was_paused and self.process:
            self.toggle()

    def set_equalizer(self, gains):
        values = [max(-12, min(12, int(value))) for value in gains]
        self.equalizer_gains = (values + [0] * 10)[:10]
        if not self.process or self.process.poll() is not None:
            return
        url, duration, position = self.url, self.duration, self.position
        was_paused = self.paused
        self.play(url, duration, position)
        if was_paused and self.process:
            self.toggle()

    def _start_process(self):
        if not shutil.which("ffplay"):
            self.playback_error.emit("Install FFmpeg (ffplay) to stream audio.")
            return
        try:
            command = ["ffplay", "-volume", str(self.volume), "-ss", str(self.position), "-nodisp", "-autoexit", "-loglevel", "error"]
            if any(self.equalizer_gains):
                filters = ",".join(
                    f"equalizer=f={frequency}:width_type=o:width=1:g={gain}"
                    for frequency, gain in zip(
                        (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000),
                        self.equalizer_gains,
                    )
                )
                command.extend(["-af", filters])
            command.append(self.url)
            self.process = subprocess.Popen(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self.paused = False
            self.timer.start()
            self.position_changed.emit(self.position)
            self.playback_state_changed.emit(True)
        except OSError as error:
            self.process = None
            self.playback_error.emit(str(error))

    def seek(self, position):
        if not self.url or not self.duration:
            return
        was_paused = self.paused
        self.position = max(0, min(int(position), self.duration))
        self._stop_process()
        self._start_process()
        if was_paused and self.process:
            self.toggle()
        self.seeked.emit(self.position)

    def toggle(self):
        if not self.process or self.process.poll() is not None:
            return
        try:
            os_signal = signal.SIGCONT if self.paused else signal.SIGSTOP
            os.kill(self.process.pid, os_signal)
            self.paused = not self.paused
            self.playback_state_changed.emit(not self.paused)
        except OSError as error:
            self.playback_error.emit(str(error))
            self.stop()

    def stop(self):
        self.url = ""
        self.duration = 0
        self.position = 0
        self._stop_process()
        self.position_changed.emit(0)
        self.playback_state_changed.emit(False)

    def _stop_process(self):
        self.timer.stop()
        process = self.process
        was_paused = self.paused
        self.process = None
        self.paused = False
        if process and process.poll() is None:
            process.terminate()
            if was_paused:
                process.send_signal(signal.SIGCONT)
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def _tick(self):
        if self.process is None:
            self.timer.stop()
            return
        if self.process.poll() is not None:
            self.process = None
            self.timer.stop()
            self.paused = False
            self.playback_state_changed.emit(False)
            self.playback_finished.emit()
            return
        if not self.paused:
            self.position += 1
            if self.duration:
                self.position = min(self.position, self.duration)
            self.position_changed.emit(self.position)
