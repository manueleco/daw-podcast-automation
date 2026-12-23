"""Reproduce an edit on a continuous master, retaining confirmed sync cues."""
from __future__ import annotations

import math
from pathlib import Path
from tempfile import TemporaryDirectory

from .audio import measure_loudness
from .clipping import verify_master
from .edits import edit_wave, plan_cuts, project_time
from .profiles import get_profile


def sync_edits(duration, cuts, first, last=None, *, offset=0, montage=None, keep_silence=False):
    """Translate the montage clock to the continuous video, not the shortened master."""
    montage = duration if montage is None else montage
    if not (0 <= offset < duration and 0 < montage <= duration - offset + .001):
        raise ValueError("La referencia no cubre el montaje original.")
    if not (0 < first < montage and (last is None or first < last < montage)):
        raise ValueError("Comprueba las posiciones de las palmadas en el original.")
    marks = [first + offset]
    head = max(0, marks[0] - .48)
    tail = min(duration, offset + montage)
    internal = []
    for cut in cuts:
        start, end = cut["start"], cut["end"]
        if start == 0:
            head = min(head, offset + end)
        elif abs(end - montage) < .001:
            tail = offset + start
        elif not (keep_silence and cut.get("reason") == "silence"):
            internal.append([start + offset, end + offset])
    if last is not None:
        marks.append(last + offset)
        tail = min(duration, marks[-1] + .65)
    if head >= tail or any(a < head or b > tail for a, b in internal):
        raise ValueError("Una palmada dejaría fuera un corte interior. Comprueba los tiempos.")
    return ([[0, head]] if head else []) + internal + ([[tail, duration]] if tail < duration else []), marks


def export_sync(source: Path, output: Path, edits: list, marks: list) -> dict:
    import numpy as np
    import soundfile as sf

    profile = get_profile("podcast-stereo")
    if output.suffix.lower() != ".wav" or output.exists() or output.is_symlink():
        raise ValueError("Elige un WAV nuevo para la edición con sincronía.")
    if any(p.suffix.lower() == ".logicx" for p in output.resolve().parents):
        raise ValueError("Guarda el resultado fuera del proyecto de Logic.")
    info = sf.info(source)
    if info.subtype != "PCM_24" or info.channels != 2 or info.samplerate != profile.sample_rate_hz:
        raise ValueError("Usa el máster continuo estéreo de 48 kHz y 24 bits.")
    rate = info.samplerate
    cuts, duration = plan_cuts(info.duration, [], False, edits, rate)
    cues = []
    for mark in marks:
        if not math.isfinite(mark) or not .05 <= mark <= info.duration - .05 or any(
                c["start"] - .08 <= mark <= c["end"] + .08 for c in cuts):
            raise ValueError("Una marca quedaría fuera de la grabación o demasiado cerca de un corte.")
        cues.append(dict(source_seconds=mark, seconds=project_time(mark, cuts)))
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        result = Path(tmp) / "edited.wav"
        edit_wave(source, cuts, destination=result)
        if sf.info(result).frames != round(duration * rate):
            raise ValueError("Duración inesperada tras aplicar la edición.")
        for cue in cues:
            def window(path, t):
                return sf.read(path, start=round(t * rate) - rate // 20, frames=rate // 10, dtype="int32")[0]
            if not np.array_equal(window(source, cue["source_seconds"]), window(result, cue["seconds"])):
                raise ValueError("No se conservó el audio de una marca de sincronía.")
        level = measure_loudness(result, profile)
        if not math.isfinite(level.integrated_lufs) or abs(level.integrated_lufs - profile.integrated_lufs) > .5:
            raise ValueError("La edición quedó fuera del objetivo de LUFS. Vuelve a medir la mezcla.")
        pcm = verify_master(result, level.true_peak_dbtp, profile.true_peak_dbtp)
        with output.open("xb"):
            pass
        try:
            result.replace(output)
        except OSError:
            output.unlink(missing_ok=True)
            raise
    return dict(duration=duration, lufs=level.integrated_lufs, dbtp=level.true_peak_dbtp,
                lra=level.loudness_range, pcm=pcm, cuts=cuts, marks=cues)
