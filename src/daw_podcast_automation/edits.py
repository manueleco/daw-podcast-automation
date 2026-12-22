from __future__ import annotations

import json
import math
import re
import unicodedata
from pathlib import Path


class QuietDetector:
    """A window is quiet only when every active input is quiet."""

    def __init__(self, rate: int):
        self.rate = rate
        self.step = rate // 20
        self.start = None
        self.ranges = []

    def begin(self, count):
        import numpy as np

        self.quiet = np.ones(count // self.step, dtype=bool)

    def observe(self, signal, offset):
        import numpy as np

        # Do not qualify partial input windows at region boundaries.
        first = (-offset) % self.step
        n = max(0, (len(signal) - first) // self.step)
        if first:
            self.quiet[offset // self.step:offset // self.step + 1] = False
        end = offset + len(signal)
        if end % self.step:
            self.quiet[end // self.step:end // self.step + 1] = False
        if n:
            chunks = signal[first:first+n*self.step].reshape(n, self.step, -1)
            index = (offset + first) // self.step
            self.quiet[index:index+n] &= (
                (abs(chunks).max(axis=(1, 2)) < 10 ** (-53/20))
                & ((chunks ** 2).mean(axis=1).max(axis=1) < 10 ** (-65/10))
            )

    def finish(self, pos):
        for i, quiet in enumerate(self.quiet):
            frame = pos + i * self.step
            if quiet and self.start is None:
                self.start = frame
            elif not quiet:
                self.close(frame)

    def close(self, frame):
        if self.start is not None and frame - self.start >= self.rate * 5:
            self.ranges.append([self.start / self.rate, frame / self.rate])
        self.start = None


def technical_breaks(path: Path, duration, quiet):
    """Only pair explicit production cues across sustained, common silence."""
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    segments = data.get("segments") if isinstance(data, dict) else data
    if not isinstance(segments, list):
        raise ValueError("Se necesita una transcripción con segmentos y tiempos del montaje.")
    breaks = []
    previous = 0
    start = None
    for segment in segments:
        if not isinstance(segment, dict):
            raise ValueError("Segmento de transcripción inválido.")
        a, b, text = (segment.get(key) for key in ("start", "end", "text"))
        if (not isinstance(text, str) or not all(type(t) in (float, int) and math.isfinite(t) for t in (a, b))
                or not previous <= a < b <= duration + .001):
            raise ValueError("Comprueba los tiempos de transcript.json en el montaje original.")
        previous = a
        words = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
        words = " ".join(re.findall("[a-z]+", words))
        if start is not None and a - start > 240:
            start = None
        if b - a > 12:
            continue
        if re.search(r"^(?:(?:hay|tenemos|tengo) (?:un )?problema con (?:mi |el |la )?"
                     r"(?:video|camara|audio)|pausa tecnica|(?:mi |el )?telefono se quedo sin bateria|"
                     r"(?:la )?camara no esta grabando)\b", words):
            if start is None and a >= .05:
                start = a
        elif start is not None and re.search(r"^(?:ya |bueno )?(?:regresamos|estamos de regreso|volvemos)\b", words):
            if (duration - a >= .05 and any(start <= x and y <= a and y-x >= 5 and x-start <= 30
                                          for x, y in quiet)):
                breaks.append((start, a))
            start = None
    return breaks


def plan_cuts(duration, quiet, shorten, edits, rate, limits=(), breaks=()):
    frames = round(duration * rate)
    requested = []
    if not isinstance(edits, list):
        raise ValueError("Se necesita una lista de cortes [inicio, fin] en segundos.")
    for pair in edits:
        if not isinstance(pair, list) or len(pair) != 2 or not all(
                type(t) in (float, int) and math.isfinite(t) for t in pair):
            raise ValueError("Corte no valido. Usa [inicio, fin] en segundos.")
        requested.append((*pair, "manual", None))
    margin = .05
    for a, b, mark in limits:
        if not any(a < stop + margin and b > start - margin for start, stop, *_ in requested):
            requested.append((a, b, "clap", mark))
    if shorten:
        for start, end in breaks:
            if not any(start < b + margin and end > a - margin for a, b, *_ in requested):
                requested.append((start, end, "technical", None))
        for start, end in quiet:
            if not any(start < b + margin and end > a - margin for a, b, *_ in requested):
                requested.append((start + 1, end - 1, "silence", None))
    cuts = []
    previous = removed = 0
    for start, end, reason, mark in sorted(requested):
        a, b = round(start * rate), round(end * rate)
        if (start < 0 or a < previous or b <= a or b > frames or
                (a - previous < rate // 20 and (cuts or a != 0)) or
                (b != frames and frames - b < rate // 20)):
            raise ValueError("Cortes superpuestos o fuera del episodio. Deja 50 ms entre cortes.")
        cuts.append({"start": a/rate, "end": b/rate, "at": (a-removed)/rate, "reason": reason})
        if mark is not None:
            cuts[-1]["clap_seconds"] = mark
        removed += b - a
        previous = b
    if frames <= removed:
        raise ValueError("El corte eliminaría todo el audio.")
    return cuts, (frames - removed) / rate


def edit_wave(path: Path, cuts: list[dict], *, destination: Path | None = None):
    import numpy as np
    import soundfile as sf

    temp = destination or path.with_suffix(".editing.wav")
    with sf.SoundFile(path) as src, sf.SoundFile(temp, "x", src.samplerate, src.channels,
                                                 subtype=src.subtype) as out:
        rate = src.samplerate
        fade = rate // 50
        ramp = np.linspace(0, 1, fade, dtype=np.float32)[:, None]
        start = 0
        for cut in [*cuts, None]:
            stop = round(cut["start"] * rate) if cut else len(src)
            src.seek(start)
            while src.tell() < stop:
                first = src.tell()
                count = min(rate, stop-first)
                if 0 < stop - first - count < fade:
                    count = stop - first
                block = src.read(count, dtype="float32", always_2d=True)
                if len(block) != count:
                    raise ValueError("No se pudo completar el corte de audio.")
                if start and first == start:
                    block[:fade] *= ramp
                if cut and src.tell() == stop:
                    block[-fade:] *= ramp[::-1]
                out.write(block)
            if cut:
                start = round(cut["end"] * rate)
    if destination is None:
        temp.replace(path)


def project_time(seconds, cuts):
    return seconds - sum(max(0, min(seconds, c["end"]) - c["start"]) for c in cuts)


def review_markers(markers, cuts):
    result = []
    for marker in markers:
        start = project_time(marker["start_seconds"], cuts)
        end = project_time(marker["end_seconds"], cuts)
        if end - start > 0.001:
            result.append(dict(marker, start_seconds=start, end_seconds=end, duration_seconds=end-start))
    for cut in cuts:
        reason = {"clap": "Palmada", "silence": "Silencio", "technical": "Pausa técnica"}.get(cut["reason"], "Edición")
        result.append(dict(start_seconds=cut["at"], end_seconds=cut["at"], label="Corte", track_name=reason))
    for entry in result:
        m, ms = divmod(round(entry["start_seconds"] * 1000), 60000)
        entry["timecode"] = f"{m//60:02}:{m%60:02}:{ms//1000:02}.{ms%1000:03}"
    return sorted(result, key=lambda x: x["start_seconds"])
