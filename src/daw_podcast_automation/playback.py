"""Local WAV transport. Keep the samples out of the webview."""
from __future__ import annotations

import math
import threading
from pathlib import Path

from .review_audio import master_file


def open_player(path: Path):
    from Foundation import NSBundle, NSURL

    framework = NSBundle.bundleWithPath_("/System/Library/Frameworks/AVFAudio.framework")
    if not framework or not framework.load():
        raise ValueError("No se pudo cargar el reproductor de macOS.")
    url = NSURL.fileURLWithPath_(str(path))
    player = framework.classNamed_("AVAudioPlayer").alloc().initWithContentsOfURL_error_(url, None)
    if not player or not player.duration():
        raise ValueError("No se pudo abrir el WAV. Comprueba los archivos de la revisión.")
    return player


class Transport:
    def __init__(self):
        self._lock = threading.Lock()
        self._player = None
        self._file = None
        self._running = False
        self._volume = 1.0

    def control(self, action, report="", source="master", seconds=0.0, volume=1.0, autoplay=False):
        with self._lock:
            if action == "load":
                self._pause()
                path = Path(report).resolve()
                if path.name != "render_report.json" or not path.is_file() or source not in ("master", "before"):
                    raise ValueError("Selecciona una mezcla válida.")
                wav = master_file(path) if source == "master" else path.with_name("before.wav")
                if not wav.is_file():
                    raise ValueError("No se encontró la mezcla sin procesar.")
                if wav != self._file:
                    self._player = open_player(wav)
                    self._file = wav
                    self._player.setVolume_(self._volume)
            player = self._player
            if action == "volume":
                if not math.isfinite(volume) or not 0 <= volume <= 1:
                    raise ValueError("Volumen fuera de rango.")
                self._volume = volume
                if player:
                    player.setVolume_(volume)
                    if volume == 0 and player.volume() != 0:
                        raise ValueError("No se pudo silenciar el reproductor.")
            if not player:
                return {"position": 0, "duration": 0, "playing": False, "ended": False}
            if action in ("load", "seek"):
                if not math.isfinite(seconds):
                    raise ValueError("Posición inválida.")
                player.setCurrentTime_(min(max(seconds, 0), player.duration()))
            if action == "play" or (action == "load" and autoplay):
                if not player.play():
                    raise ValueError("No se pudo reproducir el WAV. Revisa la salida de audio.")
                self._running = True
            elif action == "pause":
                self._pause()
            elif action not in ("load", "seek", "status", "volume"):
                raise ValueError("Acción de transporte inválida.")
            playing = bool(player.isPlaying())
            ended = self._running and not playing
            if ended:
                self._running = False
            duration = float(player.duration())
            return {"position": duration if ended else float(player.currentTime()), "duration": duration,
                    "playing": playing, "ended": ended}

    def _pause(self):
        if self._player:
            self._player.pause()
        self._running = False
