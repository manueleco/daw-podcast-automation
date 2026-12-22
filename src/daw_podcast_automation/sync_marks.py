"""Find likely sync claps at the edges of a continuous recording."""
from __future__ import annotations

from pathlib import Path


def _candidate(track: dict, tail: bool, radius: float):
    import numpy as np
    import soundfile as sf

    try:
        with sf.SoundFile(track["absolute_path"]) as audio:
            rate = audio.samplerate
            size = max(1, round(rate * .01))
            count = min(len(audio), round(radius * rate))
            start = len(audio) - count if tail else 0
            audio.seek(start)
            signal = audio.read(count - count % size, dtype="float32", always_2d=True)
    except sf.LibsndfileError as error:
        raise ValueError(f"No se pudo leer {Path(track['path']).name}. Exporta PCM WAV o AIFF.") from error
    if len(signal) < size * 60:
        return None
    blocks = signal.reshape(-1, size, signal.shape[1])
    peaks = np.max(np.abs(blocks), axis=(1, 2))
    rms = np.sqrt(np.mean(blocks**2, axis=1)).max(axis=1)
    floor = max(.001, float(np.percentile(rms, 90)))
    # Look for a strong isolated attack with a short decay. Speech and drums can also qualify.
    for i in np.argsort(peaks)[::-1]:
        if peaks[i] < 6 * floor:
            break
        if i < 25 or i + 25 >= len(peaks):
            continue
        if peaks[i] < np.max(peaks[i-2:i+3]):
            continue
        if peaks[i] < 10 * max(rms[i-25:i-2].max(), rms[i+10:i+25].max()):
            continue
        if peaks[i] < 2 * rms[i]:
            continue
        at = (start + int(i) * size) / rate
        return float(peaks[i]), round(at, 3)
    return None


def _edge_levels(tracks, mark, tail):
    """10 ms RMS per input, moving from the clap towards the programme."""
    import numpy as np
    import soundfile as sf

    levels = []
    for track in tracks:
        with sf.SoundFile(track["absolute_path"]) as audio:
            rate = audio.samplerate
            hop = max(1, round(.01 * rate))
            center = round(mark * rate)
            # Include the attack on either side of the detector's rounded timestamp.
            start = center - (300 if tail else 5) * hop
            stop = center + (5 if tail else 300) * hop
            start = max(start, center % hop)
            audio.seek(start)
            count = (min(stop, len(audio)) - start) // hop
            if count < 18:
                return None
            x = audio.read(count * hop, dtype="float32", always_2d=True)
        if tail:
            x = x[::-1]
        rms = (x.reshape(count, hop, -1) ** 2).mean(axis=1).max(axis=1)
        db = 10 * np.log10(np.maximum(rms, 1.e-12))
        peak = float(db[:10].max())
        floor = float(np.percentile(db[10:105], 15))
        # Never let speech in the first second raise the quiet threshold to speech level.
        threshold = max(-100., min(floor + 7, peak - 35)) if peak > floor + 12 else min(floor + 7, -65.)
        levels.append(db[5:] - threshold)
    count = min(map(len, levels))
    return np.max([level[:count] for level in levels], axis=0)


def _boundary(tracks, mark, tail):
    import numpy as np

    level = _edge_levels(tracks, mark, tail)
    if level is None:
        return None
    # Require a quiet interval on every channel, including room for the 20 ms fade.
    quiet = np.convolve((level <= 0).astype(int), np.ones(7, dtype=int), mode="valid") == 7
    gaps = np.flatnonzero(quiet)
    gaps = gaps[gaps >= 4]
    if not len(gaps) or gaps[0] > (20 if tail else 125):
        return None
    gap = int(gaps[0])
    if tail:
        # Keep the music tail right up to the last usable gap before the clap.
        return round(mark - (gap + 4) / 100, 3)

    # A second sustained attack before decay can be the first syllable. Do not
    # skip across it to the next pause, even if it is only on a single mic.
    for i in range(8, gap - 3):
        if level[i:i+4].min() > max(0, level[i-5:i].min() + 6):
            return None
    boundary = gap + 3
    # Leave a lead-in before the first sound, including breaths. Never jump
    # over activity or move past the first contiguous patch of room tone.
    attacks = np.flatnonzero(level[gap+7:] > 3)
    if len(attacks):
        boundary = max(boundary, gap + 7 + int(attacks[0]) - 24)
    return round(mark + boundary / 100, 3)


def sync_marks(tracks: list[dict], *, corroborate: bool = False) -> dict:
    if not tracks:
        raise ValueError("Selecciona al menos una toma.")
    duration = tracks[0]["source_duration_seconds"]
    if any(t["offset_seconds"] or abs(t["source_duration_seconds"] - duration) > .001 for t in tracks):
        raise ValueError("Busca palmadas en tomas continuas con inicio y duración comunes.")
    result = {"duration_seconds": duration, "start": None, "end": None}
    for side in ("start", "end"):
        found = [_candidate(t, side == "end", min(duration / 2, 90)) for t in tracks]
        candidates = [p for p in found if p]
        if corroborate and len(tracks) > 1:
            candidates = [p for p in candidates if sum(abs(t - p[1]) <= .04 for _, t in candidates) >= 2]
        if candidates:
            result[side] = max(candidates)[1]
        result["cut_" + side] = (_boundary(tracks, result[side], side == "end")
                                 if result[side] is not None else None)
    return result


def automatic_limits(tracks, duration, warning):
    sources = [t for t in tracks if t["role"] != "instrument"]
    if not sources or any(t["offset_seconds"] or t["trim_start_seconds"] or
                          abs(t["source_duration_seconds"] - duration) > .001 or
                          abs(t["trim_end_seconds"] - duration) > .001 for t in sources):
        warning.append("Sin recorte automático: hay límites de entrada o las tomas no comparten inicio y duración.")
        return []
    try:
        marks = sync_marks(sources, corroborate=True)
    except (ValueError, OSError, RuntimeError) as exc:
        warning.append(f"No se pudieron comprobar las palmadas: {exc}")
        return []
    start, end = marks["start"], marks["end"]
    limits = []
    if marks["cut_start"] is not None:
        limits.append((0, marks["cut_start"], start))
    elif start is not None:
        warning.append("Inicio sin recortar: no hay una pausa clara entre la palmada y el contenido.")
    if marks["cut_end"] is not None:
        limits.append((marks["cut_end"], duration, end))
    elif end is not None:
        warning.append("Final sin recortar: no hay una pausa segura antes de la palmada.")
    if not limits or duration - sum(b-a for a, b, _ in limits) < max(1, duration * .5):
        warning.append("Sin recorte automático: no hay referencias claras en los extremos.")
        return []
    warning.append("Revisa los cortes de palmada: un golpe aislado también puede ser música.")
    return limits
