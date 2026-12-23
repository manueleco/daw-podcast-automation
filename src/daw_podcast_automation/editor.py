"""Create independent platform edits from the selected review, without remixing."""
from __future__ import annotations

import json
import math
import shutil
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from .audio import measure_loudness
from .audio_folder_render import load_project
from .edits import edit_wave, plan_cuts, project_time, review_markers
from .profiles import get_profile
from .clipping import locate_peaks, verify_master
from .review_audio import master_file


def selection_plan(duration, previous, start, end, keep, rate):
    """Project the operation onto the WAV but keep the comparison in original time."""
    if (not all(type(t) in (float, int) and math.isfinite(t) for t in (start, end))
            or not 0 <= start < end <= duration or not isinstance(keep, bool)):
        raise ValueError("Elige un inicio y un fin dentro del montaje original.")
    old = [[c["start"], c["end"]] for c in previous]
    prior, current = plan_cuts(duration, [], False, old, rate)
    ranges = [[0, start], [end, duration]] if keep else [[start, end]]
    projected = [[project_time(t, prior) for t in pair] for pair in ranges]
    projected = [[a, b] for a, b in projected if round(b * rate) > round(a * rate)]
    if not projected:
        raise ValueError("La selección no cambia el audio de esta versión.")
    operation, remaining = plan_cuts(current, [], False, projected, rate)
    if remaining < 1:
        raise ValueError("Deja al menos un segundo de audio.")

    merged = []
    for a, b in sorted(old + ranges):
        if round(b * rate) == round(a * rate):
            continue
        if merged and round(a * rate) <= round(merged[-1][1] * rate):
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    cuts, expected = plan_cuts(duration, [], False, merged, rate)
    if expected != remaining:
        raise ValueError("No coinciden los tiempos del montaje y del máster.")
    for cut in cuts:
        for original in previous:
            if cut["start"] <= original.get("clap_seconds", -1) <= cut["end"]:
                cut["clap_seconds"] = original["clap_seconds"]
            if all(round(cut[k]*rate) == round(original[k]*rate) for k in ("start", "end")):
                cut["reason"] = original["reason"]
    return operation, cuts, current, expected


def cut_master(path: Path, start: float, end: float, keep: bool) -> Path:
    import soundfile as sf

    master = master_file(path)
    before = path.parent / "before.wav"
    folder = path.parent
    if folder.name.startswith("render-") and not (folder / "audio_project.json").is_file():
        folder = folder.parent
    root, project = load_project(folder)
    report = json.loads(path.read_text(encoding="utf-8"))
    duration = project["timeline"]["duration_seconds"]
    profile = get_profile(report["profile"]["name"])
    rate = profile.sample_rate_hz
    qc = report["qc"]
    operation, cuts, current, expected = selection_plan(duration, qc.get("cuts", []), start, end, keep, rate)
    for source in (master, before):
        info = sf.info(source)
        if info.samplerate != rate or abs(info.frames - round(current * rate)) > 1:
            raise ValueError("El audio no coincide con los tiempos de la revisión. Abre otra versión.")
    if shutil.disk_usage(root).free < master.stat().st_size + before.stat().st_size:
        raise ValueError("Falta espacio para guardar la versión editada.")
    markers = json.loads((root / "review_markers.json").read_text(encoding="utf-8"))["markers"]
    now = datetime.now(timezone.utc)
    out = root / now.strftime("render-%Y%m%dT%H%M%S%fZ")
    with TemporaryDirectory(prefix=".edit-", dir=root) as temp:
        work = Path(temp) / "version"
        work.mkdir()
        for source, name in ((master, "master.wav"), (before, "before.wav")):
            edit_wave(source, operation, destination=work / name)
            if abs(sf.info(work / name).frames - round(expected * rate)) > 1:
                raise ValueError("Duración incorrecta tras recortar el audio.")
        measured = measure_loudness(work / "master.wav", profile)
        if not all(math.isfinite(x) for x in (measured.integrated_lufs, measured.true_peak_dbtp, measured.target_offset)):
            raise ValueError("No se pudo medir la selección. Comprueba que no sea silencio.")
        warnings = ["Recorte sin renormalizar. Escucha las uniones antes de publicar."]
        master_pcm = verify_master(work / "master.wav", measured.true_peak_dbtp, profile.true_peak_dbtp)
        tracks = report.get("tracks", project["tracks"])
        inputs = [*project["tracks"], *tracks[len(project["tracks"]):]]
        peaks = locate_peaks(inputs, tracks, cuts, work / "master.wav")
        if peaks:
            warnings.append("Hay picos en las tomas. Escúchalos en Comparar antes de corregir.")
        if abs(measured.integrated_lufs - profile.integrated_lufs) > .5:
            warnings.append("Fuera del perfil de entrega. Revisa los LUFS y el pico real.")
        result = {
            "created_at": now.isoformat(), "render_mode": "manual_edit",
            "version": "R" if report.get("version") != "R" else "E",
            "edit_source": str(path), "selection": {"start": start, "end": end, "keep": keep},
            "project_folder": str(root), "master_path": str(out / "master.wav"), "before_path": str(out / "before.wav"),
            "profile": asdict(profile), "tracks": tracks,
            "intensity": report.get("intensity", ""),
            "final_measurement": asdict(replace(measured, input_path=out / "master.wav")),
            "qc": {"cuts": cuts, "source_peaks": peaks, "source_duration_seconds": duration, "expected_seconds": expected,
                   "master_pcm": master_pcm, "pre_limiter_peaks": qc.get("pre_limiter_peaks", []),
                   "bus_trim_db": qc.get("bus_trim_db", 0),
                   "bus_trim_mode": qc.get("bus_trim_mode", "manual"),
                   "untrimmed_peak_dbfs": qc.get("untrimmed_peak_dbfs"),
                   "channel_pairs": qc.get("channel_pairs", []),
                   "duration_seconds": sf.info(work / "master.wav").duration, "channels": sf.info(master).channels,
                   "status": "review", "lufs_tolerance": .5, "warnings": warnings,
                   "edited_markers": review_markers(markers, cuts)},
        }
        (work / "render_report.json").write_text(json.dumps(result, indent=2, allow_nan=False, default=str), encoding="utf-8")
        work.rename(out)
    return out
