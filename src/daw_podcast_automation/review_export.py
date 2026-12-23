"""Local exports from the selected review, using the original timeline."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from .audio_folder_render import load_project
from .performance import export_performance
from .review_audio import master_file, timeline_id
from .sync_export import export_sync, sync_edits


def _read(report):
    if report.name != "render_report.json":
        raise ValueError("Selecciona una revisión con máster.")
    folder = report.parent
    if folder.name.startswith("render-") and not (folder / "audio_project.json").is_file():
        folder = folder.parent
    return load_project(folder)[1], json.loads(report.read_text(encoding="utf-8"))


def _continuous(path, project, report, reference):
    import soundfile as sf

    duration = project["timeline"]["duration_seconds"]
    offset = 0
    if reference:
        other, data = _read(reference)
        if timeline_id(project) != timeline_id(other) or data["qc"].get("cuts"):
            raise ValueError("La referencia debe ser continua y del mismo montaje.")
        source = master_file(reference)
        expected = duration
    elif not report["qc"].get("cuts"):
        source, expected = master_file(path), duration
    else:
        video = report.get("video") or {}
        source = path.parent / "video.wav"
        if not source.exists():
            source = Path(video.get("delivery_path") or "")
        if not video or video.get("cuts") or not source.is_file():
            raise ValueError("Añade la referencia de video sin cortes del mismo montaje.")
        offset = video.get("montage_start_seconds", 0)
        expected = video["duration_seconds"]
    actual = sf.info(source).duration
    if abs(expected - actual) > .001 or offset < 0 or duration + offset > actual + .001:
        raise ValueError("La duración de la referencia no coincide con el montaje.")
    return source, offset, actual


def performance_tracks(project, report, start, end, offset):
    tracks = {t["id"]: t for t in project["tracks"]}
    selected = {}
    for channel in report["tracks"]:
        track = tracks.get(channel["id"])
        if track is None:
            if channel["role"] != "instrument":
                raise ValueError("Falta una pista del montaje. Vuelve a analizar el proyecto.")
            track = channel
        begin = track["offset_seconds"]
        stop = begin + track["duration_seconds"]
        if begin >= end or stop <= start:
            continue
        if start < begin - .00001 or end > stop + .00001:
            raise ValueError(f"El tramo cruza el límite de {track['name']}. Selecciona una sola toma.")
        path = Path(track.get("absolute_path") or track["path"])
        if not path.is_absolute() or not path.is_file():
            raise ValueError(f"Falta la pista local: {track['name']}.")
        stat = path.stat()
        if (stat.st_size != track.get("source_size", stat.st_size)
                or stat.st_mtime_ns != track.get("source_mtime_ns", stat.st_mtime_ns)):
            raise ValueError(f"Cambió la pista {track['name']}. Analiza el proyecto de nuevo.")
        selected[channel["id"]] = dict(name=track["name"], path=str(path),
            offset_seconds=offset + begin - track.get("trim_start_seconds", 0),
            gain_db=channel["render_gain_db"])
    for pair in report["qc"].get("channel_pairs", []):
        first, second = pair["tracks"]
        if (first in selected and second in selected and "gain_db" in selected[first]
                and abs(pair["correlation"]) >= .999 and pair.get("coverage", 0) >= .9):
            selected[second].pop("gain_db", None)
    return list(selected.values())


def export_selection(path, reference, destination, mode, start, end, keep_silence=False):
    project, report = _read(path)
    if not destination.is_dir() or any(p.suffix.lower() == ".logicx"
                                       for p in (destination, *destination.parents)):
        raise ValueError("Elige una carpeta fuera de Logic.")
    if destination.is_relative_to(Path(project["source_folder"]).resolve()):
        raise ValueError("Elige una carpeta fuera de los audios originales.")
    source, offset, duration = _continuous(path, project, report, reference)
    montage = project["timeline"]["duration_seconds"]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    if mode == "music":
        if not (end is not None and 0 <= start < end <= montage):
            raise ValueError("Comprueba los límites de la interpretación.")
        tracks = performance_tracks(project, report, start, end, offset)
        target = destination / f"Composición {stamp}"
        with TemporaryDirectory(dir=destination) as tmp:
            plan = Path(tmp) / "plan.json"
            plan.write_text(json.dumps(dict(start=start+offset, end=end+offset,
                                            reference=str(source), tracks=tracks)), encoding="utf-8")
            result = export_performance(plan, target)
        count = len(result["tracks"])
        return dict(folder=str(target), summary="Una sola fuente, sin separación." if count == 1
                    else f"{count} pistas alineadas a 48 kHz. No sumes las alternativas.")
    if mode != "sync":
        raise ValueError("Selecciona un tipo de exportación.")
    edits, marks = sync_edits(duration, report["qc"].get("cuts", []), start, end,
                             offset=offset, montage=montage, keep_silence=keep_silence)
    name = "Con cortes y palmadas" if end is not None else "Con cortes y palmada inicial"
    target = destination / f"{name} {stamp}"
    with TemporaryDirectory(dir=destination) as tmp:
        folder = Path(tmp) / "export"
        result = export_sync(source, folder / f"{name}.wav", edits, marks)
        (folder / "export.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
        folder.rename(target)
    return dict(folder=str(target), summary=f"{result['lufs']:.2f} LUFS, {result['dbtp']:.2f} dBTP.")
