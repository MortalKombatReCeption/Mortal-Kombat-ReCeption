"""Play a sound file in the editor: Qt Multimedia when it is there (wav, ogg, mp3, flac ... through
its FFmpeg backend), else the system's player (Windows: winsound for WAV, else the default program;
Linux: pw-play / paplay / aplay / ffplay)."""
import os
import shutil
import subprocess
import sys

from PySide6 import QtCore

try:
    from PySide6 import QtMultimedia
except Exception:           # PySide6-Essentials (Windows) has no Qt Multimedia
    QtMultimedia = None


class Player(QtCore.QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc = None
        self.mp = None
        self.tried = False

    def _qt(self):
        """the Qt player, made on first use. The devices must be listed BEFORE a QAudioOutput is made:
        without that the QAudioOutput constructor hung every time on some PipeWire setups."""
        if not self.tried:
            self.tried = True
            if QtMultimedia is not None:
                try:
                    dev = QtMultimedia.QMediaDevices.audioOutputs()
                    if dev:
                        self.out = QtMultimedia.QAudioOutput(QtMultimedia.QMediaDevices.defaultAudioOutput(), self)
                        self.mp = QtMultimedia.QMediaPlayer(self)
                        self.mp.setAudioOutput(self.out)
                except Exception:
                    self.mp = None
        return self.mp

    def play(self, path):
        self.stop()
        if not path or not os.path.exists(path):
            return False
        if self._qt() is not None:
            self.mp.setSource(QtCore.QUrl.fromLocalFile(os.path.abspath(path)))
            self.mp.play()
            return True
        if sys.platform == "win32":
            if path.lower().endswith(".wav"):
                import winsound
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            else:
                os.startfile(path)          # noqa: the default program for that file type
            return True
        for cmd in (["pw-play"], ["paplay"], ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"], ["aplay", "-q"]):
            if shutil.which(cmd[0]) and (cmd[0] != "aplay" or path.lower().endswith(".wav")):
                self.proc = subprocess.Popen(cmd + [path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
        return False

    def stop(self):
        if self.mp is not None:
            self.mp.stop()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.proc = None
        if sys.platform == "win32" and self.mp is None:
            try:
                import winsound
                winsound.PlaySound(None, 0)
            except Exception:
                pass
