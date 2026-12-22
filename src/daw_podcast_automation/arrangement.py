from __future__ import annotations

import math
import re
import struct
from pathlib import Path

from .audio import probe_audio_stream


def _markers(data: bytes) -> dict[str, int]:
    count, = struct.unpack_from(">H", data)
    cursor = 2
    markers = {}
    for _ in range(count):
        _, sample, size = struct.unpack_from(">HIB", data, cursor)
        name = data[cursor + 7:cursor + 7 + size].decode("ascii", "replace").strip()
        markers[name] = sample
        cursor += 6 + ((size + 2) & ~1)
    return markers


def _position(path: Path, rate: int, duration: float) -> tuple[float, float, float, str] | None:
    # Only read headers and small metadata chunks, even when MARK follows the audio.
    with path.open("rb") as stream:
        header = stream.read(12)
        aiff = header[:4] == b"FORM" and header[8:] in (b"AIFF", b"AIFC")
        if not aiff and not (header[:4] == b"RIFF" and header[8:] == b"WAVE"):
            return None
        while len(chunk := stream.read(8)) == 8:
            size = int.from_bytes(chunk[4:], "big" if aiff else "little")
            if not aiff and chunk[:4] == b"bext" and size >= 346:
                data = stream.read(346)
                if len(data) == 346:
                    return int.from_bytes(data[338:], "little") / rate, 0, duration, "bwf"
                return None
            if aiff and chunk[:4] == b"MARK" and 2 <= size <= 1_048_576:
                try:
                    marks = _markers(stream.read(size))
                except struct.error:
                    return None
                stamps = [int(m[1]) for name in marks if (m := re.fullmatch(r"Timestamp:\s*(\d+)", name))]
                if len(stamps) != 1:
                    return None
                start = marks.get("Start", 0) / rate
                end = marks.get("End", round(duration * rate)) / rate
                if 0 <= start < end <= duration + 0.001:
                    return stamps[0] / rate + start, start, end, "aiff"
                return None
            stream.seek(size + size % 2, 1)
    return None


def _number(value: object, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"Valor no valido en {field}.") from None
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{field} debe ser un numero positivo o cero.")
    return number


def arrange(tracks: list[dict], *, allow_review: bool = False) -> dict:
    if not tracks:
        raise ValueError("Selecciona al menos un archivo de audio.")
    positions = []
    for track in tracks:
        path = Path(track["absolute_path"])
        stream = probe_audio_stream(path)
        duration = stream.duration_seconds
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError(f"Duracion desconocida en {path.name}. Exporta el canal en WAV o AIFF.")
        track.update(source_duration_seconds=duration, sample_rate_hz=stream.sample_rate_hz,
                     channels=stream.channels, source_size=path.stat().st_size,
                     source_mtime_ns=path.stat().st_mtime_ns)
        positions.append(_position(path, stream.sample_rate_hz, duration))

    explicit = [t.get("offset_seconds") is not None for t in tracks]
    stamped = all(positions) and len({p[3] for p in positions if p}) == 1
    origin = min(p[0] for p in positions) if stamped else 0
    warning = ""
    if any(explicit) and not all(explicit):
        warning = "Faltan posiciones. Indica el inicio en segundos de cada archivo habilitado."
    elif not all(explicit) and len(tracks) > 1:
        names = [Path(t["path"]).stem.casefold() for t in tracks]
        bases = [re.sub(r"#\d+$", "", name) for name in names]
        duplicate = len(set(bases)) < len(bases)
        if not stamped:
            lengths = [t["source_duration_seconds"] for t in tracks]
            if any(positions) or duplicate or max(lengths) - min(lengths) > 0.05:
                warning = "Hay posibles tomas distintas. Ajusta los inicios, excluye archivos o confirma que arrancan juntos."
        elif max(p[0] for p in positions) - origin > 12 * 3600:
            warning = "Los tiempos de grabacion abarcan mas de 12 horas. Revisa los inicios."
        elif duplicate:
            ends = {}
            for base, (time, start, end, _), track in sorted(zip(bases, positions, tracks), key=lambda x: x[1][0]):
                previous = ends.get(base)
                overlap = previous[0] - time if previous else 0
                if overlap > 0.05 or overlap >= end - start or (previous and overlap >= previous[2]):
                    warning = "Hay tomas superpuestas del mismo canal. Revisa los inicios y los archivos activos."
                elif overlap > 0:
                    track["fade_in_seconds"] = previous[1]["fade_out_seconds"] = round(overlap, 8)
                ends[base] = time + end - start, track, end - start

    if warning and not allow_review:
        raise ValueError(warning)
    for track, pos in zip(tracks, positions):
        duration = track["source_duration_seconds"]
        time, start, end, method = pos if stamped else (0, 0, duration, "aligned")
        if track.get("offset_seconds") is not None:
            method = "manual"
            for key in ("fade_in_seconds", "fade_out_seconds"):
                track[key] = min(0.05, _number(track.get(key, 0), key))
            offset = _number(track["offset_seconds"], "offset_seconds")
            start = _number(track.get("trim_start_seconds", 0), "trim_start_seconds")
            end = _number(track.get("trim_end_seconds", duration), "trim_end_seconds")
        else:
            offset = time - origin
        if start >= end or end > duration + 0.001 or offset > 86400:
            raise ValueError(f"Revisa el inicio y los recortes de {track['name']}.")
        track.update(offset_seconds=round(offset, 8), trim_start_seconds=round(start, 8),
                     trim_end_seconds=round(end, 8), position_source=method,
                     duration_seconds=round(end - start, 8))
    return {"warning": warning, "duration_seconds": round(max(t["offset_seconds"] + t["duration_seconds"]
                                                             for t in tracks), 6),
            "tracks": tracks}
