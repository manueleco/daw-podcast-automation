from __future__ import annotations

import csv
import json
import math
import plistlib
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from .analyze import analyze_track
from .arrangement import arrange
from .paths import DEFAULT_OUTPUT_ROOT
from .profiles import get_profile


AUDIO_EXTENSIONS = {".wav", ".wave", ".aif", ".aiff", ".caf", ".mp3", ".m4a", ".flac"}
IGNORED_AUDIO_DIRS = {"bounces", "bounce", "bounce-auto", "exports", "masters", "runtime-logs"}


class AudioFolderProjectError(RuntimeError):
    pass


@dataclass(frozen=True)
class AudioFolderConfigSummary:
    source_folder: Path
    config_path: Path
    track_count: int


@dataclass(frozen=True)
class AudioFolderProjectSummary:
    source_folder: Path
    project_folder: Path
    config_path: Path
    project_json_path: Path
    timeline_json_path: Path
    timeline_csv_path: Path
    review_md_path: Path
    track_count: int
    marker_count: int
    review_marker_count: int
    automation_point_count: int


def init_audio_folder_config(
    source_folder: Path,
    *,
    output_path: Path | None = None,
    project_name: str | None = None,
) -> AudioFolderConfigSummary:
    source_folder = _resolve_source_folder(source_folder)
    selection = _logic_selection(source_folder)
    tracks = _discover_audio_tracks(source_folder, selection)
    if not tracks:
        raise AudioFolderProjectError(f"No se encontraron audios en: {source_folder}")

    if output_path is None:
        output_path = DEFAULT_OUTPUT_ROOT / f"{_safe_slug(source_folder.name)}__audio-folder-config.json"
    output_path = output_path.expanduser().resolve()
    if output_path.exists() or output_path.suffix.lower() != ".json" or output_path.is_relative_to(source_folder):
        raise ValueError("Elige un JSON nuevo fuera de la carpeta de origen.")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "schema_version": 1,
        "bus_trim_db": "auto",
        "logic_selection": selection,
        "project_name": project_name or source_folder.name,
        "source_folder": str(source_folder),
        "notes": [
            "Edita role si quieres forzar speech, music, sfx, noise u other.",
            "Los paths pueden ser relativos al source_folder.",
        ],
        "tracks": [
            {
                "id": _track_id(index, path),
                "name": path.stem,
                "path": path.relative_to(source_folder).as_posix() if path.is_relative_to(source_folder) else str(path),
                "role": _infer_role(path),
                "enabled": True,
                "gain_db": 0.0,
                "notes": "",
            }
            for index, path in enumerate(tracks, start=1)
        ],
    }
    with output_path.open("x", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
    return AudioFolderConfigSummary(
        source_folder=source_folder,
        config_path=output_path,
        track_count=len(tracks),
    )


def build_audio_folder_project(
    source_folder: Path,
    *,
    config_path: Path | None = None,
    output_root: Path | None = None,
    project_name: str | None = None,
    profile_name: str = "podcast-stereo",
    window_seconds: float = 0.25,
    delta_db: float = 6.0,
    silence_top_db: float = 35.0,
    min_segment_seconds: float = 1.0,
    max_gain_db: float = 6.0,
    max_tracks: int | None = None,
    marker_gap_seconds: float = 8.0,
    min_review_marker_seconds: float = 2.0,
) -> AudioFolderProjectSummary:
    source_folder = _resolve_source_folder(source_folder)
    profile = get_profile(profile_name)
    config = _load_or_create_config(source_folder, config_path=config_path, project_name=project_name)
    if config.get("logic_selection") and not config.get("selection_confirmed"):
        raise ValueError("Verifica Mute, Solo y regiones en Logic antes de mezclar. Confirma la selección de tomas.")
    tracks = _enabled_tracks(source_folder, config)
    if max_tracks is not None:
        if max_tracks <= 0:
            raise ValueError("`max_tracks` debe ser mayor a 0.")
        tracks = tracks[:max_tracks]
    if not tracks:
        raise AudioFolderProjectError("No hay tracks habilitados para analizar.")

    layout = arrange(tracks)
    config = dict(config, source_folder=str(source_folder), tracks=tracks)
    config.setdefault("bus_trim_db", "auto")
    output_root = (output_root or DEFAULT_OUTPUT_ROOT).expanduser().resolve()
    if output_root.is_relative_to(source_folder):
        raise ValueError("Elige una salida fuera de la carpeta de origen.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    safe_name = _safe_slug(str(project_name or config.get("project_name") or source_folder.name))
    project_folder = output_root / f"{safe_name}__audio-folder-project-{stamp}"
    reports_folder = project_folder / "track-reports"
    project_folder.mkdir(parents=True, exist_ok=False)
    reports_folder.mkdir(parents=True, exist_ok=True)

    config_output_path = project_folder / "audio-folder-config.json"
    _write_json(config_output_path, config)

    track_payloads: list[dict[str, object]] = []
    timeline_events: list[dict[str, object]] = []
    automation_points: list[dict[str, object]] = []

    for index, track in enumerate(tracks, start=1):
        track_path = Path(str(track["absolute_path"]))
        print(f"[stage:analysis] Archivo {index}/{len(tracks)}", flush=True)
        report_path = reports_folder / f"{index:04d}__analysis.json"
        summary = analyze_track(
            input_path=track_path,
            report_path=report_path,
            profile_name=profile.name,
            window_seconds=window_seconds,
            delta_db=delta_db,
            silence_top_db=silence_top_db,
            min_segment_seconds=min_segment_seconds,
            max_gain_db=max_gain_db,
            role=track["role"],
        )
        report = json.loads(report_path.read_text(encoding="utf-8"))
        track_payload = {
            **track,
            "index": index,
            "integrated_lufs": report["overall_loudness"]["integrated_lufs"],
            "true_peak_dbtp": report["overall_loudness"]["true_peak_dbtp"],
            "speech_reference_lufs": report["references"]["speech_reference_short_term_lufs"],
            "speech_seconds": round(sum(w["duration_seconds"] for w in report["windows"]
                                        if w["classification"] == "speech"), 3),
            "analysis_report": str(report_path),
            "marker_count": summary.marker_count,
            "automation_point_count": summary.automation_point_count,
        }
        track_payloads.append(track_payload)
        events, points = _place_report(report, track_payload)
        if track["role"] == "speech":
            track_payload["speech_regions"] = [
                [e["start_seconds"], e["end_seconds"]] for e in events
                if e["type"] == "marker" and e["classification"] == "speech"
            ]
        timeline_events.extend(events)
        automation_points.extend(points)

    timeline_events.sort(key=lambda item: (float(item["start_seconds"]), int(item["track_index"]), str(item["type"])))
    automation_points.sort(key=lambda item: (float(item["time_seconds"]), int(item["track_index"])))
    review_markers = consolidate_timeline_events(
        timeline_events,
        marker_gap_seconds=marker_gap_seconds,
        min_duration_seconds=min_review_marker_seconds,
    )

    project_payload = {
        "schema_version": 2,
        "project_type": "audio_folder_review_project",
        "project_name": project_name or config.get("project_name") or source_folder.name,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_folder": str(source_folder),
        "profile": asdict(profile),
        "logic_selection": config.get("logic_selection"),
        "analysis_settings": {
            "window_seconds": window_seconds,
            "delta_db": delta_db,
            "silence_top_db": silence_top_db,
            "min_segment_seconds": min_segment_seconds,
            "max_gain_db": max_gain_db,
        },
        "tracks": track_payloads,
        "timeline": {
            "duration_seconds": layout["duration_seconds"],
            "time_base": "episode_seconds",
            "event_count": len(timeline_events),
            "review_marker_count": len(review_markers),
            "events_json": "timeline_events.json",
            "events_csv": "timeline_events.csv",
            "review_markers_json": "review_markers.json",
            "review_md": "REVIEW_TIMELINE.md",
        },
        "automation_draft": {
            "point_count": len(automation_points),
            "points": automation_points,
            "logic_translation_status": "pending",
        },
        "next_steps": [
            "Revisar REVIEW_TIMELINE.md para segmentos de Dialogo, Musica y Revision.",
            "Si cambias roles o posiciones, genera una revision nueva.",
            "Generar el master offline y revisar el informe.",
        ],
    }

    project_json_path = project_folder / "audio_project.json"
    timeline_json_path = project_folder / "timeline_events.json"
    review_markers_json_path = project_folder / "review_markers.json"
    timeline_csv_path = project_folder / "timeline_events.csv"
    review_md_path = project_folder / "REVIEW_TIMELINE.md"

    _write_json(project_json_path, project_payload)
    _write_json(timeline_json_path, {"events": timeline_events})
    _write_json(review_markers_json_path, {"markers": review_markers})
    _write_timeline_csv(timeline_csv_path, timeline_events)
    _write_review_markdown(review_md_path, project_payload, review_markers, timeline_events)

    return AudioFolderProjectSummary(
        source_folder=source_folder,
        project_folder=project_folder,
        config_path=config_output_path,
        project_json_path=project_json_path,
        timeline_json_path=timeline_json_path,
        timeline_csv_path=timeline_csv_path,
        review_md_path=review_md_path,
        track_count=len(track_payloads),
        marker_count=sum(1 for item in timeline_events if item["type"] == "marker"),
        review_marker_count=len(review_markers),
        automation_point_count=len(automation_points),
    )


def consolidate_timeline_events(
    events: list[dict[str, object]],
    *,
    marker_gap_seconds: float = 8.0,
    min_duration_seconds: float = 2.0,
) -> list[dict[str, object]]:
    candidates = [
        event
        for event in events
        if str(event.get("label") or "")
        and str(event.get("label")) != "Revision"
        and float(event.get("duration_seconds") or 0.0) >= 0.0
    ]
    candidates.sort(
        key=lambda item: (
            int(item.get("track_index") or 0),
            str(item.get("label") or ""),
            float(item.get("start_seconds") or 0.0),
        )
    )

    merged: list[dict[str, object]] = []
    for event in candidates:
        if not merged or not _can_merge_marker(merged[-1], event, marker_gap_seconds):
            merged.append(_marker_from_event(event))
            continue
        _merge_marker(merged[-1], event)

    filtered = [
        marker
        for marker in merged
        if float(marker["duration_seconds"]) >= min_duration_seconds
        or str(marker["status"]) in {"too_loud", "too_quiet"}
    ]
    filtered.sort(key=lambda item: (float(item["start_seconds"]), int(item["track_index"]), str(item["label"])))
    return filtered


def _can_merge_marker(current: dict[str, object], event: dict[str, object], marker_gap_seconds: float) -> bool:
    return (
        current["track_id"] == event.get("track_id")
        and current["label"] == event.get("label")
        and current["status"] == event.get("status")
        and current["classification"] == event.get("classification")
        and float(event.get("start_seconds") or 0.0) - float(current["end_seconds"]) <= marker_gap_seconds
    )


def _marker_from_event(event: dict[str, object]) -> dict[str, object]:
    start_seconds = float(event.get("start_seconds") or 0.0)
    end_seconds = float(event.get("end_seconds") or start_seconds)
    return {
        "label": str(event.get("label") or "Revision"),
        "classification": str(event.get("classification") or "other"),
        "status": str(event.get("status") or "ok"),
        "start_seconds": round(start_seconds, 3),
        "end_seconds": round(end_seconds, 3),
        "duration_seconds": round(max(0.0, end_seconds - start_seconds), 3),
        "timecode": _format_timecode(start_seconds),
        "track_id": event.get("track_id"),
        "track_index": event.get("track_index"),
        "track_name": event.get("track_name"),
        "track_role": event.get("track_role"),
        "event_count": 1,
        "max_suggested_gain_db": round(float(event.get("suggested_gain_db") or 0.0), 3),
    }


def _merge_marker(current: dict[str, object], event: dict[str, object]) -> None:
    end_seconds = max(float(current["end_seconds"]), float(event.get("end_seconds") or current["end_seconds"]))
    start_seconds = float(current["start_seconds"])
    current_gain = float(current.get("max_suggested_gain_db") or 0.0)
    event_gain = float(event.get("suggested_gain_db") or 0.0)
    current["end_seconds"] = round(end_seconds, 3)
    current["duration_seconds"] = round(max(0.0, end_seconds - start_seconds), 3)
    current["event_count"] = int(current["event_count"]) + 1
    current["max_suggested_gain_db"] = round(event_gain if abs(event_gain) > abs(current_gain) else current_gain, 3)


def _resolve_source_folder(source_folder: Path) -> Path:
    source_folder = source_folder.expanduser().resolve()
    if not source_folder.exists():
        raise FileNotFoundError(f"No existe la carpeta de audios: {source_folder}")
    if not source_folder.is_dir():
        raise AudioFolderProjectError(f"La ruta no es una carpeta: {source_folder}")
    if "bounce-auto" in (part.casefold() for part in source_folder.parts):
        raise ValueError("Selecciona el proyecto, no la carpeta de entregas bounce-auto.")
    return source_folder


def _interface_hint(folder: Path) -> str | None:
    # Some Logic alternatives repeat the device label 64 bytes later.
    # A saved device is not proof of routing or of the hardware used on a take.
    path = folder / "ProjectData"
    try:
        if path.is_symlink() or not path.is_file():
            return None
        with path.open("rb") as handle:
            data = handle.read(2 * 1024 * 1024)
    except OSError:
        return None
    labels = set()
    for match in re.finditer(rb"Scarlett \d{1,2}i\d{1,2} (?:1st|2nd|3rd|4th) Gen\x00", data):
        field = match.group().ljust(64, b"\x00")
        if data.startswith(field + match.group(), match.start()):
            labels.add(match.group()[:-1].decode("ascii"))
    return labels.pop() if len(labels) == 1 else None


def _logic_selection(source: Path):
    root = source.parent if source.name.lower() == "audio files" else source
    packages = [root] if root.suffix.lower() == ".logicx" else list(root.glob("*.logicx"))
    if not packages:
        return None
    if len(packages) > 1:
        raise ValueError("Hay varios proyectos de Logic. Selecciona el paquete .logicx o una configuración.")
    package = packages[0]
    selection = {"project": package.name, "variant": None, "mute_verified": False}
    info_path = package / "Resources/ProjectInformation.plist"
    if not info_path.is_file():
        return selection
    info = plistlib.loads(info_path.read_bytes())
    variant = int(info.get("ActiveVariant", 0))
    selection.update(variant=variant, name=info.get("VariantNames", {}).get(str(variant), package.stem))
    folder = package / "Alternatives" / f"{variant:03d}"
    if device := _interface_hint(folder):
        selection["interface_hint"] = device
    if (folder / "WindowImage.jpg").is_file():
        selection["snapshot"] = str(folder / "WindowImage.jpg")
    if (folder / "MetaData.plist").is_file():
        metadata = plistlib.loads((folder / "MetaData.plist").read_bytes())
        selection["files"] = metadata.get("AudioFiles", [])
        selection["unused"] = metadata.get("UnusedAudioFiles", [])
    return selection


def _discover_audio_tracks(source_folder: Path, selection=None) -> list[Path]:
    if selection is None:
        selection = _logic_selection(source_folder)
    if selection and "files" in selection:
        base = source_folder
        if source_folder.suffix.lower() == ".logicx":
            base = (source_folder.parent if (source_folder.parent / ".musicapps-project-folder").exists()
                    else source_folder / "Media")
        elif source_folder.name.lower() == "audio files":
            base = source_folder.parent
        tracks = []
        for item in selection["files"]:
            if item in selection.get("unused", []):
                raise ValueError("Logic marca el mismo audio como usado y no usado. Revisa la alternativa.")
            path = base / item
            if (not path.resolve().is_relative_to(base.resolve()) or
                    (source_folder.name.lower() == "audio files" and not path.resolve().is_relative_to(source_folder)) or
                    any(p.casefold() in IGNORED_AUDIO_DIRS for p in path.relative_to(base).parts)):
                raise ValueError("La alternativa incluye medios externos. Consolida los audios en Logic.")
            if not path.is_file() or path.suffix.lower() not in AUDIO_EXTENSIONS:
                raise ValueError(f"No se pudo resolver el audio de Logic: {path.name}")
            if path not in tracks:
                tracks.append(path)
        return sorted(tracks)
    scan_root = source_folder / "Audio Files"
    if source_folder.suffix.lower() == ".logicx":
        scan_root = source_folder / "Media" / "Audio Files"
    if not scan_root.exists():
        scan_root = source_folder

    tracks = [
        path
        for path in scan_root.rglob("*")
        if path.is_file()
        and path.suffix.lower() in AUDIO_EXTENSIONS
        and not path.name.startswith(".")
        and not any("__audio-folder-project-" in part for part in path.relative_to(source_folder).parts)
        and not any(part.lower().endswith(".logicx") for part in path.relative_to(source_folder).parts[:-1])
        and not any(part.lower() in IGNORED_AUDIO_DIRS for part in path.relative_to(source_folder).parts)
    ]
    return sorted(tracks, key=lambda item: item.relative_to(source_folder).as_posix().lower())


def _load_or_create_config(
    source_folder: Path,
    *,
    config_path: Path | None,
    project_name: str | None,
) -> dict[str, object]:
    if config_path is not None:
        config_path = config_path.expanduser().resolve()
        if not config_path.exists():
            raise FileNotFoundError(f"No existe la configuracion: {config_path}")
        if config_path.exists():
            payload = json.loads(config_path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise AudioFolderProjectError("El config debe ser un objeto JSON.")
            current = _logic_selection(source_folder)
            previous = payload.get("logic_selection")
            if previous and current and previous.get("variant") != current.get("variant"):
                raise ValueError("Cambió la alternativa activa en Logic. Vuelve a leer las tomas.")
            if current:
                payload["logic_selection"] = current
            return payload

    selection = _logic_selection(source_folder)
    tracks = _discover_audio_tracks(source_folder, selection)
    return {
        "schema_version": 1,
        "logic_selection": selection,
        "project_name": project_name or source_folder.name,
        "source_folder": str(source_folder),
        "tracks": [
            {
                "id": _track_id(index, path),
                "name": path.stem,
                "path": path.relative_to(source_folder).as_posix() if path.is_relative_to(source_folder) else str(path),
                "role": _infer_role(path),
                "enabled": True,
                "gain_db": 0.0,
                "notes": "",
            }
            for index, path in enumerate(tracks, start=1)
        ],
    }


def _enabled_tracks(source_folder: Path, config: dict[str, object]) -> list[dict[str, object]]:
    raw_tracks = config.get("tracks", [])
    if not isinstance(raw_tracks, list):
        raise AudioFolderProjectError("`tracks` debe ser una lista en el config.")

    enabled: list[dict[str, object]] = []
    for index, item in enumerate(raw_tracks, start=1):
        if not isinstance(item, dict):
            raise AudioFolderProjectError("Cada track del config debe ser un objeto.")
        if item.get("enabled", True) is False or item.get("muted") is True:
            continue
        raw_path = str(item.get("path", "")).strip()
        if not raw_path:
            raise AudioFolderProjectError(f"Track {index} no tiene path.")
        path = Path(raw_path)
        absolute_path = path if path.is_absolute() else source_folder / path
        absolute_path = absolute_path.expanduser().resolve()
        if not absolute_path.exists():
            raise FileNotFoundError(f"No existe el audio configurado: {absolute_path}")
        if not absolute_path.is_file() or absolute_path.suffix.lower() not in AUDIO_EXTENSIONS:
            raise ValueError(f"Archivo de audio no valido: {raw_path}")
        gain = float(item.get("gain_db") or 0)
        if not math.isfinite(gain) or not -96 <= gain <= 24:
            raise ValueError("gain_db debe estar entre -96 y +24.")
        enabled.append(
            {
                **{k: item[k] for k in ("offset_seconds", "trim_start_seconds", "trim_end_seconds",
                                         "fade_in_seconds", "fade_out_seconds") if k in item},
                "id": str(item.get("id") or _track_id(index, absolute_path)),
                "name": str(item.get("name") or absolute_path.stem),
                "path": raw_path,
                "role": _normalize_role(str(item.get("role") or _infer_role(absolute_path))),
                "absolute_path": str(absolute_path),
                "gain_db": gain,
                "notes": str(item.get("notes") or ""),
            }
        )
    if len({t["id"] for t in enabled}) != len(enabled):
        raise ValueError("Cada archivo necesita un id distinto.")
    return enabled


def inspect_folder(source: Path, config_path: Path | None = None) -> dict:
    source = _resolve_source_folder(source)
    config = _load_or_create_config(source, config_path=config_path, project_name=None)
    layout = arrange(_enabled_tracks(source, config), allow_review=True)
    layout["bus_trim_db"] = config.get("bus_trim_db", "auto")
    layout["logic"] = config.get("logic_selection")
    if layout["logic"]:
        device = layout["logic"].get("interface_hint")
        hint = f"Interfaz guardada en Logic: {device}." if device else ""
        layout["warning"] = " ".join(filter(None, (
            layout["warning"], hint,
            "Verifica Mute, Solo y regiones en Logic. La lista de medios no confirma qué se escucha.",
        )))
    return layout


def _place_report(report: dict, track: dict) -> tuple[list, list]:
    start = track["trim_start_seconds"]
    end = track["trim_end_seconds"]
    shift = track["offset_seconds"] - start
    events = []
    for event in _events_from_report(report, track):
        a = max(start, event["start_seconds"])
        b = min(end, event["end_seconds"])
        if b <= a:
            continue
        event.update(start_seconds=round(a + shift, 6), end_seconds=round(b + shift, 6),
                     timecode=_format_timecode(a + shift), duration_seconds=round(b-a, 6))
        events.append(event)
    local = _automation_from_report(report, track)
    points = []
    for first, last in zip(local[::2], local[1::2]):
        a = max(start, first["time_seconds"])
        b = min(end, last["time_seconds"])
        if b <= a:
            continue
        for point, time in [(first, a + shift), (last, b + shift)]:
            points.append(dict(point, time_seconds=round(time, 6), timecode=_format_timecode(time)))
    return events, points


def _events_from_report(report: dict[str, object], track: dict[str, object]) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    markers = report.get("markers", [])
    if isinstance(markers, list):
        for marker in markers:
            if not isinstance(marker, dict):
                continue
            events.append(
                _timeline_event(
                    event_type="marker",
                    label=str(marker.get("label") or _label_for_role(str(track["role"]))),
                    classification=str(marker.get("classification") or "other"),
                    status="ok",
                    start_seconds=float(marker.get("start_seconds") or 0.0),
                    end_seconds=float(marker.get("end_seconds") or marker.get("start_seconds") or 0.0),
                    track=track,
                    confidence=float(marker.get("confidence") or 0.0),
                    suggested_gain_db=0.0,
                )
            )

    segments = report.get("segments", [])
    if isinstance(segments, list):
        for segment in segments:
            if not isinstance(segment, dict):
                continue
            status = str(segment.get("status") or "ok")
            classification = str(segment.get("classification") or "other")
            if status == "ok" and classification in {"speech", "music"}:
                continue
            label = "Revision"
            if status == "too_quiet":
                label = "Revision: bajo"
            elif status == "too_loud":
                label = "Revision: alto"
            events.append(
                _timeline_event(
                    event_type="review",
                    label=label,
                    classification=classification,
                    status=status,
                    start_seconds=float(segment.get("start_seconds") or 0.0),
                    end_seconds=float(segment.get("end_seconds") or segment.get("start_seconds") or 0.0),
                    track=track,
                    confidence=0.5,
                    suggested_gain_db=float(segment.get("average_suggested_gain_db") or 0.0),
                )
            )
    return events


def _automation_from_report(report: dict[str, object], track: dict[str, object]) -> list[dict[str, object]]:
    draft = report.get("automation_draft", {})
    if not isinstance(draft, dict):
        return []
    points = draft.get("volume_points", [])
    if not isinstance(points, list):
        return []
    output: list[dict[str, object]] = []
    for point in points:
        if not isinstance(point, dict):
            continue
        output.append(
            {
                "time_seconds": round(float(point.get("time_seconds") or 0.0), 3),
                "timecode": _format_timecode(float(point.get("time_seconds") or 0.0)),
                "gain_db": float(point.get("gain_db") or 0.0),
                "role": str(point.get("role") or ""),
                "classification": str(point.get("classification") or "other"),
                "label": str(point.get("label") or ""),
                "track_id": track["id"],
                "track_index": track["index"],
                "track_name": track["name"],
                "track_role": track["role"],
            }
        )
    return output


def _timeline_event(
    *,
    event_type: str,
    label: str,
    classification: str,
    status: str,
    start_seconds: float,
    end_seconds: float,
    track: dict[str, object],
    confidence: float,
    suggested_gain_db: float,
) -> dict[str, object]:
    return {
        "type": event_type,
        "label": label,
        "classification": classification,
        "status": status,
        "start_seconds": round(start_seconds, 3),
        "end_seconds": round(end_seconds, 3),
        "duration_seconds": round(max(0.0, end_seconds - start_seconds), 3),
        "timecode": _format_timecode(start_seconds),
        "track_id": track["id"],
        "track_index": track["index"],
        "track_name": track["name"],
        "track_role": track["role"],
        "confidence": round(confidence, 3),
        "suggested_gain_db": round(suggested_gain_db, 3),
    }


def _write_timeline_csv(path: Path, events: list[dict[str, object]]) -> None:
    columns = [
        "timecode",
        "start_seconds",
        "end_seconds",
        "type",
        "label",
        "status",
        "classification",
        "track_index",
        "track_name",
        "track_role",
        "suggested_gain_db",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for event in events:
            writer.writerow({column: event.get(column, "") for column in columns})


def _write_review_markdown(
    path: Path,
    project: dict[str, object],
    review_markers: list[dict[str, object]],
    detail_events: list[dict[str, object]],
) -> None:
    lines = [
        "# Review Timeline",
        "",
        f"Project: {project['project_name']}",
        f"Source: {project['source_folder']}",
        f"Profile: {project['profile']['name']}",
        "",
        "## Tracks",
        "",
    ]
    for track in project["tracks"]:
        lines.append(
            f"- {track['index']}. {track['name']} | role={track['role']} | "
            f"inicio={_format_timecode(float(track['offset_seconds']))} | "
            f"duration={_format_timecode(float(track['duration_seconds']))} | "
            f"LUFS={track['integrated_lufs']} | TP={track['true_peak_dbtp']}"
        )

    lines.extend(["", "## Review Markers", ""])
    if not review_markers:
        lines.append("- Sin eventos relevantes.")
    for marker in review_markers:
        lines.append(
            f"- {marker['timecode']} | {marker['label']} | {marker['track_name']} | "
            f"{marker['status']} | duration={_format_timecode(float(marker['duration_seconds']))} | "
            f"events={marker['event_count']} | gain~={marker['max_suggested_gain_db']} dB"
        )

    lines.extend(["", "## Detail Sample", ""])
    if not detail_events:
        lines.append("- Sin eventos detallados.")
    for event in detail_events[:120]:
        lines.append(
            f"- {event['timecode']} | {event['label']} | {event['track_name']} | "
            f"{event['status']} | gain={event['suggested_gain_db']} dB"
        )
    if len(detail_events) > 120:
        lines.append(f"- ... {len(detail_events) - 120} eventos mas en timeline_events.csv/json")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=True), encoding="utf-8")


def _infer_role(path: Path) -> str:
    name = path.name.lower()
    if any(token in name for token in ("music", "musica", "song", "bed", "stinger", "intro", "outro")):
        return "music"
    if any(token in name for token in ("sfx", "fx", "sound", "effect")):
        return "sfx"
    if any(token in name for token in ("noise", "room", "ambience", "ambiente")):
        return "noise"
    # A microphone name cannot confirm dialogue-only material.
    return "auto"


def _normalize_role(role: str) -> str:
    normalized = role.strip().lower() or "auto"
    aliases = {
        "dialogo": "speech",
        "dialogue": "speech",
        "voz": "speech",
        "musica": "music",
        "ambience": "noise",
        "ambiente": "noise",
    }
    normalized = aliases.get(normalized, normalized)
    if normalized not in {"auto", "speech", "music", "sfx", "noise", "other"}:
        return "auto"
    return normalized


def _label_for_role(role: str) -> str:
    if role == "speech":
        return "Dialogo"
    if role == "music":
        return "Musica"
    if role == "noise":
        return "Ruido"
    return "Revision"


def _track_id(index: int, path: Path) -> str:
    return f"track_{index:02d}_{_safe_slug(path.stem)}"


def _safe_slug(value: str) -> str:
    output = []
    for char in value.lower():
        if char.isalnum():
            output.append(char)
        elif char in {" ", "-", "_", "#"}:
            output.append("-")
    slug = "".join(output).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug or "audio-project"


def _format_timecode(seconds: float) -> str:
    total_seconds, milliseconds = divmod(round(seconds * 1000), 1000)
    minutes, second = divmod(total_seconds, 60)
    hour, minute = divmod(minutes, 60)
    return f"{hour:02d}:{minute:02d}:{second:02d}.{milliseconds:03d}"
