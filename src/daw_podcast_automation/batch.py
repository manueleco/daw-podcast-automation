from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .audio_folder_project import build_audio_folder_project
from .audio_folder_render import render_audio_folder_master
from .paths import DEFAULT_OUTPUT_ROOT
from .runtime_logs import log_exception


def run_batch(sources: list[Path], *, output_root: Path | None, profile_name: str,
              process: bool = True, stems: bool = False, shorten: bool = False,
              project_bounce: bool = False, intensity: str = "balanced", video: bool = False) -> tuple[Path, list[dict]]:
    root = (output_root or DEFAULT_OUTPUT_ROOT).expanduser().resolve()
    inputs = [p.expanduser().resolve() for p in sources]
    if not inputs or len(set(inputs)) != len(inputs):
        raise ValueError("Selecciona una o mas carpetas de episodios sin repetir.")
    if any(root.is_relative_to(p) for p in inputs):
        raise ValueError("El destino debe estar fuera de los episodios.")
    root.mkdir(exist_ok=True, parents=True)
    name = datetime.now(timezone.utc).strftime("batch_report-%Y%m%dT%H%M%S%fZ.json")
    path = root / name
    results = []
    for index, source in enumerate(inputs, 1):
        print(f"[stage:batch] Episodio {index}/{len(inputs)}: {source.name}", flush=True)
        record = {"source": str(source)}
        try:
            if (source / "audio_project.json").is_file():
                project = source
            else:
                config = source / "audio-folder-config.json"
                project = build_audio_folder_project(
                    source, output_root=root, profile_name=profile_name,
                    config_path=config if config.is_file() else None,
                ).project_folder
            record["project"] = str(project)
            summary = render_audio_folder_master(project, profile_name=profile_name, process=process, stems=stems,
                                                 shorten=shorten, project_bounce=project_bounce, intensity=intensity, video=video)
            if summary.video_path:
                record["video"] = str(summary.video_path)
            if summary.video_delivery_path:
                record["video_delivery"] = str(summary.video_delivery_path)
            if summary.delivery_path:
                record["delivery"] = str(summary.delivery_path)
            record.update(status=summary.qc_status, master=str(summary.master_path),
                          report=str(summary.render_report_path), warnings=summary.warnings)
            print(f"render_report_path: {summary.render_report_path}", flush=True)
        except Exception as exc:
            log_exception("batch")
            record.update(status="error", error=str(exc))
            print(f"error: {source.name}: {exc}", flush=True)
        results.append(record)
        tmp = path.with_suffix(".tmp")
        with tmp.open("x", encoding="utf-8") as handle:
            json.dump({"total": len(inputs), "episodes": results}, handle, indent=2)
        tmp.replace(path)
        print(f"episode_status: {record['status']}", flush=True)
    return path, results
