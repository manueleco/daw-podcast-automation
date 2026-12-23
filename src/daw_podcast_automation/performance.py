"""Export an auditioned interval on the continuous recording clock."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from .audio import measure_loudness
from .clipping import scan_pcm
from .profiles import get_profile
from .music_project import music_project

RATE = 48000


def _read(path, offset, frames):
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly

    with sf.SoundFile(path) as audio:
        rate = audio.samplerate
        begin = round(offset * rate)
        if audio.channels not in (1, 2) or begin < 0 or begin + round(frames * rate / RATE) > len(audio):
            raise ValueError(f"Se necesita una toma mono o estéreo que cubra el tramo: {path.name}")
        audio.seek(begin)
        data = audio.read(math.ceil(frames * rate / RATE), dtype="float32", always_2d=True)
    if rate != RATE:
        divisor = math.gcd(RATE, rate)
        data = resample_poly(data, RATE // divisor, rate // divisor, axis=0)
    if len(data) < frames or not np.isfinite(data).all():
        raise ValueError(f"Audio incompleto o no válido: {path.name}")
    return data[:frames]


def _bounce(path, data):
    import soundfile as sf

    sf.write(path, data, RATE, subtype="PCM_24")
    pcm = scan_pcm(path)
    if pcm["full_scale_samples"] or pcm["peak_dbfs"] is None:
        raise ValueError(f"Mezcla en silencio o al límite: {path.name}")
    levels = measure_loudness(path, get_profile("podcast-stereo"))
    if not math.isfinite(levels.integrated_lufs) or levels.true_peak_dbtp >= 0:
        raise ValueError(f"Revisa el nivel de {path.name}")
    return dict(file=path.name, integrated_lufs=levels.integrated_lufs, lra=levels.loudness_range,
                true_peak_dbtp=levels.true_peak_dbtp, pcm=pcm)


def export_performance(plan: Path, output: Path) -> dict:
    import numpy as np
    import soundfile as sf

    plan = plan.expanduser().resolve(strict=True)
    cfg = json.loads(plan.read_text(encoding="utf-8"))
    output = output.expanduser().absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError("Elige una carpeta nueva para la interpretación.")
    if any(p.suffix.lower() == ".logicx" for p in (output.resolve(), *output.resolve().parents)):
        raise ValueError("Guarda el resultado fuera del proyecto de Logic.")
    start, end = float(cfg["start"]), float(cfg["end"])
    if not (0 <= start < end and 3 <= end - start <= 900 and math.isfinite(end)):
        raise ValueError("Elige entre 3 segundos y 15 minutos de interpretación.")
    frames = round(end * RATE) - round(start * RATE)
    tracks = cfg["tracks"]
    if not isinstance(tracks, list) or not tracks:
        raise ValueError("Faltan las pistas de la interpretación.")
    output.parent.mkdir(exist_ok=True, parents=True)
    report = dict(start=start, end=end, rate=RATE, frames=frames, tracks=[])
    with TemporaryDirectory(dir=output.parent, prefix=".performance-") as temp:
        folder = Path(temp) / "export"
        folder.mkdir()
        reference = _read(plan.parent / cfg["reference"], start, frames)
        report["reference"] = _bounce(folder / "Referencia.wav", np.broadcast_to(reference, (frames, 2)))
        del reference
        mix = np.zeros((frames, 2), dtype="float32")
        for index, track in enumerate(tracks, 1):
            name = re.sub(r"[/\\:\x00-\x1f]", "-", track["name"]).strip()[:100]
            offset = float(track.get("offset_seconds", 0))
            samples = _read(plan.parent / track["path"], start - offset, frames)
            gain = track.get("gain_db")
            group = "Pistas" if gain is not None else "Alternativas"
            path = folder / group / f"{index:02} {name}.wav"
            path.parent.mkdir(exist_ok=True)
            sf.write(path, samples, RATE, subtype="FLOAT")
            report["tracks"].append(dict(file=path.relative_to(folder).as_posix(), offset_seconds=offset,
                                         channels=samples.shape[1], gain_db=gain, pcm=scan_pcm(path)))
            if gain is not None:
                if not -90 <= gain <= 48:
                    raise ValueError("Ganancia fuera de rango.")
                mix += samples * 10 ** (gain / 20)
        peak = float(np.max(np.abs(mix)))
        if not math.isfinite(peak) or peak < 1e-6:
            raise ValueError("Mezcla vacía. Comprueba las pistas y gain_db.")
        # A single trim leaves the dynamics and original files intact.
        trim = min(36, -4 - 20 * math.log10(peak))
        mix *= 10 ** (trim / 20)
        for key, block in (("fade_in", mix), ("fade_out", mix[::-1])):
            duration = float(cfg.get(key, 0.02))
            if not 0 <= duration <= 1:
                raise ValueError("El fundido debe durar entre 0 y 1 segundo.")
            count = round(duration * RATE)
            block[:count] *= np.linspace(0, 1, count, dtype="float32")[:, None]
            report[key] = duration
        report["trim_db"] = trim
        report["mix"] = _bounce(folder / "Composicion.wav", mix)
        del block, mix, samples
        music_project(folder, output, report, output.name)
        (folder / "export.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        folder.rename(output)
    return report
