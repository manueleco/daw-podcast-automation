from __future__ import annotations

import hashlib
import json
import re
import subprocess
from functools import lru_cache
from pathlib import Path

from .audio import resolve_media_tool
from .mix import _curve
from .clipping import scan_pcm


def timeline_id(project: dict) -> str:
    fields = ("absolute_path", "source_size", "source_mtime_ns", "offset_seconds",
              "trim_start_seconds", "trim_end_seconds")
    sources = [[track[key] for key in fields] for track in project["tracks"]]
    return hashlib.sha256(json.dumps([project["timeline"]["duration_seconds"], sources]).encode()).hexdigest()


def master_file(report: Path) -> Path:
    if report.name != "render_report.json" or not report.is_file():
        raise ValueError("Selecciona una revisión con máster.")
    path = report.parent / "master.wav"
    if not path.exists():
        stored = json.loads(report.read_text(encoding="utf-8")).get("master_path")
        if not isinstance(stored, str):
            raise ValueError("Esta revisión no tiene un máster WAV disponible.")
        path = Path(stored)
    if not path.is_absolute() or path.suffix.lower() != ".wav" or not path.is_file():
        raise ValueError("No se encontró el máster WAV. Revisa la carpeta de la mezcla.")
    return path


def waveform(path: Path, bins: int = 2048) -> list[int]:
    """Absolute peak of either channel per bin. Only keep one audio block in memory."""
    stat = path.stat()
    return _waveform(path, bins, stat.st_mtime_ns, stat.st_size)


@lru_cache(maxsize=6)
def _waveform(path, bins, mtime_ns, size):
    import numpy as np
    import soundfile as sf

    with sf.SoundFile(path) as audio:
        if not len(audio):
            raise ValueError("El máster está vacío.")
        count = min(len(audio), bins)
        edges = np.linspace(0, len(audio), count + 1, dtype=np.int64)
        peaks = np.zeros(count, dtype=np.float32)
        pos = 0
        for block in audio.blocks(blocksize=131072, dtype="float32", always_2d=True):
            end = pos + len(block)
            first, last = np.searchsorted(edges, [pos, end - 1], side="right") - 1
            starts = np.maximum(0, edges[first:last + 1] - pos)
            # Each bin spans whole frames, so the two maxima can share one reduction.
            values = np.maximum.reduceat(np.abs(block).reshape(-1), starts * audio.channels)
            np.maximum(peaks[first:last + 1], values, out=peaks[first:last + 1])
            pos = end
    return np.rint(np.clip(peaks, 0, 1) * 1000).astype(int).tolist()


@lru_cache(maxsize=6)
def _short_term(path, mtime_ns, size):
    """EBU R128 trailing three-second windows, sampled twice per second."""
    cmd = [resolve_media_tool("ffmpeg"), "-nostdin", "-v", "error", "-i", str(path),
           "-map", "0:a:0", "-af", "ebur128=metadata=1,ametadata=mode=print:key=lavfi.r128.S:file=-",
           "-f", "null", "-"]
    output = subprocess.run(cmd, capture_output=True, check=True, text=True).stdout
    frames = re.findall(r"lavfi\.r128\.S=(-?[\d.]+)", output)
    if not frames:
        raise ValueError("No se pudieron medir los LUFS de este archivo.")
    return [None] + [round(float(frames[i]), 1) if i >= 29 else None
                     for i in range(4, len(frames), 5)]


def _levels(path):
    stat = path.stat()
    return _short_term(path, stat.st_mtime_ns, stat.st_size)


def review_levels(report: Path) -> dict:
    import numpy as np

    master = master_file(report)
    data = json.loads(report.read_text(encoding="utf-8"))
    rate = data["profile"]["sample_rate_hz"]
    lanes = []
    for track in data.get("tracks", []):
        if track["role"] not in ("speech", "auto"):
            continue
        points = track.get("ride", [])
        if not points and track.get("speech_segments"):
            start = round(track["offset_seconds"] * rate)
            end = start + round(track["duration_seconds"] * rate)
            x, y = _curve(track["speech_segments"], start, end, rate)
            points = np.column_stack((x / rate, y)).tolist()
        lanes.append(dict(name=track["name"], points=points))
    return {"step": 0.5, "master": _levels(master), "before": _levels(report.parent / "before.wav"),
            "pcm": scan_pcm(master),
            "target": data["profile"]["integrated_lufs"], "lanes": lanes}
