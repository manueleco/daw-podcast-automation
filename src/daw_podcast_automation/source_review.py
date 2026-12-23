"""Find possible source overloads in a continuous Logic bounce, without opening Logic."""
from __future__ import annotations

import hashlib
import json
from math import gcd
from pathlib import Path
from tempfile import NamedTemporaryFile

from .audio_folder_project import _discover_audio_tracks, _logic_selection
from .audio_folder_render import load_project
from .clipping import measure_events, scan_pcm, source_events
from .edits import project_time
from .review_audio import master_file, timeline_id


_RATE = 2000
_MAX_MATCHES = 64


def _mono(audio, start, frames, channel=None):
    from scipy.signal import resample_poly

    audio.seek(start)
    samples = audio.read(frames, always_2d=True, dtype="float32")
    mono = samples.mean(axis=1) if channel is None else samples[:, channel]
    divisor = gcd(_RATE, audio.samplerate)
    return resample_poly(mono, _RATE // divisor, audio.samplerate // divisor)


def _reference(path):
    import numpy as np
    import soundfile as sf

    with sf.SoundFile(path) as audio:
        if not 0 < len(audio) <= 3 * 3600 * audio.samplerate:
            raise ValueError("Elige una referencia continua de hasta tres horas.")
        return np.concatenate([_mono(audio, start, audio.samplerate * 30)
                               for start in range(0, len(audio), audio.samplerate * 30)])


def _match(reference, sample):
    """Reject ambiguous repeats. Compare normalized scores, not the loudest section."""
    import numpy as np
    from scipy.signal import correlate

    n = len(sample)
    if n < _RATE // 2 or n > len(reference):
        return None
    sample = sample - sample.mean()
    norm = np.linalg.norm(sample)
    if norm < 1e-5:
        return None
    candidates = []
    stride = 60 * _RATE
    for pos in range(0, len(reference)-n+1, stride):
        chunk = reference[pos:pos+stride+n-1]
        sums = np.cumsum(np.r_[0., chunk * chunk], dtype=np.float64)
        energy = sums[n:] - sums[:-n]
        scores = np.abs(correlate(chunk, sample, mode="valid", method="fft"))
        scores /= norm * np.sqrt(np.maximum(energy, n * 1e-8))
        for _ in range(2):
            i = int(scores.argmax())
            candidates.append((float(scores[i]), pos + i))
            scores[max(0, i-_RATE//4):i+_RATE//4+1] = 0
    candidates.sort(reverse=True)
    best, index = candidates[0]
    rival = max((s for s, i in candidates if abs(i-index) > _RATE//4), default=0)
    if best < .5 or best-rival < .15:
        return None
    # A shared slate can dominate the score even in the wrong take.
    flank = n // 3
    context = np.r_[sample[:flank], sample[-flank:]]
    matched = np.r_[reference[index:index+flank], reference[index+n-flank:index+n]]
    if abs(np.dot(context, matched)) < .35 * max(1e-8, np.linalg.norm(context) * np.linalg.norm(matched)):
        return None
    return index/_RATE, round(min(best, 1.), 3)


def match_logic_sources(project: Path, continuous: Path) -> dict:
    import soundfile as sf

    selection = _logic_selection(project)
    if not selection or not selection.get("files"):
        raise ValueError("Selecciona un proyecto con medios en la alternativa activa de Logic.")
    paths = _discover_audio_tracks(project, selection)
    reference = None
    hits = []
    unresolved = []
    skipped = attempted = 0
    partial = False
    for path in paths:
        try:
            pcm = scan_pcm(path, locate=True)
        except RuntimeError:
            skipped += 1
            continue
        partial |= pcm["truncated"]
        if not pcm["runs"]:
            continue
        if reference is None:
            reference = _reference(continuous)
        with sf.SoundFile(path) as audio:
            rate = audio.samplerate
            track = dict(name=path.stem, trim_start_seconds=0, trim_end_seconds=len(audio)/rate, offset_seconds=0)
            for event in source_events(pcm, track):
                if attempted >= _MAX_MATCHES:
                    partial = True
                    break
                attempted += 1
                t = event["source_seconds"]
                step = rate // gcd(rate, _RATE)
                start = max(0, round((t-1)*rate/step) * step)
                sample = _mono(audio, start, rate*2, event["channel"]-1)
                match = _match(reference, sample)
                if not match:
                    unresolved.append({k: event[k] for k in ("track", "channel", "source_seconds", "samples")})
                    continue
                position, confidence = match
                event.update(original_seconds=position+t-start/rate, correlation=confidence)
                hits.append(event)
    hits.sort(key=lambda hit: hit["original_seconds"])
    return dict(events=hits, files=len(paths), unmatched=len(unresolved), unresolved=unresolved,
                unreadable=skipped, partial=partial)


def matched_delivery(hits, cuts, master):
    kept = [dict(hit, seconds=project_time(hit["original_seconds"], cuts)) for hit in hits
            if not any(c["start"] <= hit["original_seconds"] < c["end"] for c in cuts)]
    return measure_events(kept, master)


def _key(report):
    files = [report, master_file(report)]
    stamps = [(str(path), path.stat().st_size, path.stat().st_mtime_ns) for path in files]
    return hashlib.sha256(json.dumps(stamps).encode()).hexdigest()


def read_audit(report, directory):
    try:
        data = json.loads((directory / (_key(report) + ".json")).read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("events"), list):
            return data
    except (OSError, ValueError):
        return None


def audit_reviews(project, reports, directory):
    """Keep local results outside Logic, even for an old or read-only review."""
    import soundfile as sf

    if not 1 <= len(reports) <= 3:
        raise ValueError("Abre entre una y tres revisiones del mismo montaje.")
    versions = []
    timeline = continuous = None
    for path in reports:
        master = master_file(path)
        root = path.parent
        if root.name.startswith("render-") and not (root / "audio_project.json").is_file():
            root = root.parent
        _, data = load_project(root)
        current = timeline_id(data)
        if timeline and current != timeline:
            raise ValueError("Las versiones no comparten el mismo montaje.")
        timeline = current
        report = json.loads(path.read_text(encoding="utf-8"))
        cuts = report["qc"].get("cuts", [])
        duration = data["timeline"]["duration_seconds"] - sum(c["end"]-c["start"] for c in cuts)
        if abs(sf.info(master).duration - duration) > .05:
            raise ValueError("El WAV no corresponde al reloj del montaje. Revisa los cortes y los extremos.")
        if not cuts and (continuous is None or report.get("version") == "V"):
            continuous = master
        versions.append((path, _key(path), master, cuts))
    if not continuous:
        raise ValueError("Añade una referencia sin cortes antes de buscar picos en las tomas.")
    summary = match_logic_sources(project, continuous)
    hits = summary.pop("events")
    results = []
    for _, _, master, cuts in versions:
        retained = matched_delivery(hits, cuts, master)
        results.append(dict(summary, events=retained, removed=len(hits) - len(retained)))
    if any(_key(path) != key for path, key, _, _ in versions):
        raise ValueError("Cambió la revisión durante el análisis. Vuelve a abrirla.")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    for (_, key, _, _), result in zip(versions, results):
        with NamedTemporaryFile("w", dir=directory, encoding="utf-8", delete=False) as temp:
            json.dump(result, temp, allow_nan=False)
        Path(temp.name).replace(directory / (key + ".json"))
    return results
