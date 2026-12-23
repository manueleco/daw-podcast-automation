from __future__ import annotations

import errno
import json
import math
import os
import shutil
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from .audio import correct_loudness, measure_loudness, probe_audio_stream
from .audio_folder_project import AudioFolderProjectError, _enabled_tracks
from .mix import render_mix, plan_mix
from .edits import edit_wave, plan_cuts, review_markers, technical_breaks
from .delivery import deliver
from .profiles import get_profile
from .riding import apply_riding
from .video import continuous_mix, video_plan
from .sync_marks import automatic_limits
from .clipping import locate_peaks, scan_pcm, verify_master


@dataclass(frozen=True)
class AudioFolderRenderSummary:
    project_folder: Path
    preview_mix_path: Path
    master_path: Path
    render_report_path: Path
    track_count: int
    target_integrated_lufs: float
    final_integrated_lufs: float
    final_true_peak_dbtp: float
    qc_status: str
    warnings: tuple[str, ...]
    delivery_path: Path | None = None
    video_path: Path | None = None
    video_delivery_path: Path | None = None


def load_project(path: Path) -> tuple[Path, dict]:
    path = path.expanduser().resolve()
    if path.is_dir():
        path = path / "audio_project.json"
    if path.name != "audio_project.json" or not path.is_file():
        raise ValueError("Selecciona una carpeta que contenga audio_project.json.")
    project = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(project, dict) or project.get("project_type") != "audio_folder_review_project":
        raise ValueError("Proyecto de revision no valido.")
    if project.get("schema_version") != 2:
        raise ValueError("Esta revision antigua no tiene montaje verificado. Genera otra desde la carpeta de audios.")
    return path.parent, project


def _validate_sources(folder, project):
    source = Path(project["source_folder"]).resolve()
    if folder.is_relative_to(source):
        raise ValueError("La revision debe estar fuera de la carpeta de origen.")
    config = json.loads((folder / "audio-folder-config.json").read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("Configuracion no valida.")
    enabled = _enabled_tracks(source, config)
    tracks = project["tracks"]
    if not enabled or len(enabled) != len(tracks):
        raise ValueError("Cambio la seleccion de archivos. Genera otra revision.")
    for track, item in zip(tracks, enabled):
        for field in ("id", "absolute_path", "role", "offset_seconds", "trim_start_seconds", "trim_end_seconds"):
            if track.get(field) != item.get(field):
                raise ValueError(f"Cambio {field}. Genera otra revision.")
        track["gain_db"] = item["gain_db"]
        stat = Path(item["absolute_path"]).stat()
        if stat.st_size != track["source_size"] or stat.st_mtime_ns != track["source_mtime_ns"]:
            raise ValueError(f"Cambio {track['name']}. Vuelve a analizar la fuente.")
    trim = config.get("bus_trim_db", "auto")
    if trim == "auto":
        return tracks, trim
    if type(trim) not in (int, float) or not -24 <= trim <= 0:
        raise ValueError("bus_trim_db debe ser auto o un número entre -24 y 0 dB.")
    return tracks, float(trim)


def _check_measurement(measured):
    if not all(math.isfinite(x) for x in (measured.integrated_lufs, measured.true_peak_dbtp, measured.target_offset)):
        raise ValueError("La mezcla es silenciosa, demasiado corta o no se puede normalizar.")


def _publish(source: Path, destination: Path, *, keep_source=False):
    """Prefer a hard link. exFAT needs a separate file for the uncut video mix."""
    try:
        os.link(source, destination)
    except OSError as exc:
        if exc.errno not in (errno.ENOTSUP, errno.EPERM, errno.EXDEV, errno.ENOSYS, errno.EINVAL):
            raise
        with source.open("rb") as src, destination.open("xb") as out:
            try:
                shutil.copyfileobj(src, out, length=1024 * 1024)
                out.flush()
                if out.tell() != source.stat().st_size:
                    raise OSError("Copia incompleta en el volumen de salida.")
            except BaseException:
                destination.unlink(missing_ok=True)
                raise
        if not keep_source:
            source.unlink()


def _master(preview, path, profile):
    print("[stage:master] Midiendo la mezcla", flush=True)
    target = replace(profile, true_peak_dbtp=profile.true_peak_dbtp - 0.3)
    for attempt in range(2):
        measurement = measure_loudness(preview, target)
        _check_measurement(measurement)
        print(f"[stage:master] Normalizando y verificando WAV (pasada {attempt+1})", flush=True)
        correct_loudness(preview, path, target, measurement,
                         sample_rate_hz=profile.sample_rate_hz, channel_mode=profile.channel_mode)
        print("[stage:verify] Verificando LUFS y pico del WAV", flush=True)
        final = measure_loudness(path, profile)
        _check_measurement(final)
        error = profile.integrated_lufs - final.integrated_lufs
        excess = final.true_peak_dbtp - profile.true_peak_dbtp
        if abs(error) <= 0.5 and excess <= 0:
            return measurement, final
        target = replace(target, integrated_lufs=target.integrated_lufs + max(-2, min(2, error)),
                         true_peak_dbtp=target.true_peak_dbtp - max(0, excess) - 0.2)
    raise AudioFolderProjectError(
        f"Fuera de perfil tras dos pasadas ({final.integrated_lufs} LUFS, {final.true_peak_dbtp} dBTP). "
        "Revisa la mezcla. Se mantuvieron los resultados anteriores."
    )


def _instrument(path, start, gain, duration):
    path = path.expanduser().resolve()
    if path.suffix.lower() not in {".wav", ".aiff", ".aif", ".caf"} or not path.is_file():
        raise ValueError("Exporta el instrumento de Logic a WAV, AIFF o CAF desde el inicio del proyecto.")
    if not math.isfinite(start) or start < 0 or not math.isfinite(gain) or not -96 <= gain <= 24:
        raise ValueError("Revisa la posición y nivel del instrumento.")
    length = min(duration, probe_audio_stream(path).duration_seconds - start)
    if length <= 0:
        raise ValueError("El inicio del montaje queda fuera del instrumento exportado.")
    track = dict(name=path.stem, role="instrument", offset_seconds=0.0, duration_seconds=length,
                 absolute_path=str(path), trim_start_seconds=start, trim_end_seconds=start + length,
                 position_source="manual")
    item = dict(id="logic-instrument", name=path.stem, path=str(path), role="instrument",
                offset_seconds=0.0, duration_seconds=length, trim_start_seconds=start, trim_end_seconds=start + length,
                render_gain_db=gain, common_gain_db=0, filters=[], speech_segments=[], ride=[])
    return track, item


def render_audio_folder_master(
    project_path: Path,
    *,
    output_path: Path | None = None,
    profile_name: str | None = None,
    stems: bool = False,
    process: bool = True,
    shorten: bool = False,
    cuts: list | None = None,
    project_bounce: bool = False,
    intensity: str = "balanced",
    instrument: Path | None = None,
    instrument_start: float = 0.0,
    instrument_gain: float = 0.0,
    video: bool = False,
    auto_claps: bool = False,
) -> AudioFolderRenderSummary:
    folder, project = load_project(project_path)
    profile = get_profile(profile_name or project["profile"]["name"])
    tracks, bus_trim_db = _validate_sources(folder, project)
    duration = project["timeline"]["duration_seconds"]
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Duracion de episodio no valida.")
    if cuts is not None:
        plan_cuts(duration, [], False, cuts, profile.sample_rate_hz)
    master = output_path.expanduser().resolve() if output_path else folder / "master.wav"
    if output_path and (master.exists() or master.suffix.lower() != ".wav"
                        or master.is_relative_to(Path(project["source_folder"]).resolve())
                        or master in (folder / "before.wav", folder / "preview_mix.wav", folder / "video.wav")):
        raise ValueError("Elige otro WAV nuevo fuera del origen, distinto de las mezclas.")
    # Keep every successful run available for comparison.
    destination = folder
    if any((folder / name).exists() or (folder / name).is_symlink() for name in
           ("preview_mix.wav", "before.wav", "master.wav", "video.wav", "render_report.json", "stems")):
        destination = folder / datetime.now(timezone.utc).strftime("render-%Y%m%dT%H%M%S%fZ")
    if not output_path:
        master = destination / "master.wav"
    segments = process and intensity == "segments"
    points = project["automation_draft"]["points"] if segments else []
    plan = plan_mix(tracks, points, process=process)
    if process and not segments:
        print("[stage:riding] Calculando curvas de voz", flush=True)
        apply_riding(folder, tracks, plan, intensity)
    if instrument:
        extra, channel = _instrument(instrument, instrument_start, instrument_gain, duration)
        if any(Path(t["absolute_path"]).resolve() == Path(extra["absolute_path"]) for t in tracks):
            raise ValueError("El instrumento ya forma parte del montaje.")
        tracks = [*tracks, extra]
        plan.append(channel)
    restored = video_plan(tracks, plan) if video else None
    video_path = destination / "video.wav" if video else None
    video_delivery = None
    samples = profile.sample_rate_hz * (1 if profile.channel_mode == "mono" else 2)
    needed = duration * (13 + (4 * len(tracks) if stems else 0))
    if bus_trim_db == "auto":
        needed += 4 * (restored[2] if restored else duration)
    if video:
        needed += 10 * (restored[2] if restored else duration)
    if shutil.disk_usage(folder).free < samples * needed:
        raise ValueError("Espacio insuficiente para las mezclas y pistas solicitadas.")
    preview = destination / "preview_mix.wav"
    report_path = destination / "render_report.json"
    warnings = []
    limits = []
    if auto_claps:
        print("[stage:sync] Buscando palmadas en las tomas originales", flush=True)
        limits = automatic_limits(tracks, duration, warnings)
    delivery_path = None
    with TemporaryDirectory(prefix=".mix-", dir=folder) as temp:
        work = Path(temp)
        metrics = render_mix(work, tracks, plan, profile, duration, stems=stems, process=process,
                             bus_trim_db=bus_trim_db)
        for pair in metrics["channel_pairs"]:
            first, second = pair["names"]
            state = "se refuerzan" if pair["correlation"] > 0 else "tienen polaridad opuesta"
            warnings.append(f"{first} y {second} {state} ({pair['sum_vs_louder_db']:+.1f} dB frente al canal "
                            "más fuerte). Revisa la suma. No se modificaron sus faders.")
        quiet = metrics["quiet_ranges"]
        breaks = technical_breaks(folder / "transcript.json", duration, quiet) if shorten else []
        edits, duration = plan_cuts(duration, quiet, shorten, cuts if cuts is not None else [],
                                    profile.sample_rate_hz, limits, breaks)
        if any(c["reason"] == "technical" for c in edits):
            warnings.append("Se acortaron pausas técnicas según la transcripción. Escucha cada regreso.")
        metrics["pause_review"] = [
            {"start": start, "end": end, "listen_from": max(0, start - 15)}
            for start, end in quiet if end - start >= 10 and start >= 15
            and not any(c["start"] <= start and c["end"] >= end for c in edits)
        ]
        if limits and sum(c["reason"] == "clap" for c in edits) != len(limits):
            warnings.append("Se omitió un límite de palmada por coincidir con una edición manual.")
        metrics.update(cuts=edits, source_duration_seconds=project["timeline"]["duration_seconds"])
        block_peaks = metrics.pop("block_peaks")
        continuous_peak = max(block_peaks, key=lambda p: p["dbfs"], default=None)
        retained = (p for p in block_peaks if not any(c["start"] <= p["seconds"] < c["end"] for c in edits))
        metrics["max_retained_block_peak"] = max(retained, key=lambda p: p["dbfs"], default=None)
        if video and edits and not restored:
            _publish(work / preview.name, work / "continuous.wav", keep_source=True)
        if edits:
            print(f"[stage:edit] Aplicando {len(edits)} cortes sincronizados", flush=True)
            for path in (work / "before.wav", work / preview.name, *(work / "stems").glob("*.wav")):
                edit_wave(path, edits)
            warnings.append("Se acortó la mezcla para plataformas. Comprueba los empalmes.")
            markers = json.loads((folder / "review_markers.json").read_text(encoding="utf-8"))["markers"]
            metrics["edited_markers"] = review_markers(markers, edits)
        print("[stage:verify] Comprobando clipping en tomas y mezcla", flush=True)
        for track, item in zip(tracks, plan):
            try:
                item["source_pcm"] = scan_pcm(Path(track["absolute_path"]), locate=True)
            except RuntimeError as exc:
                warnings.append(f"{item['name']}: no se pudo comprobar el PCM nativo ({exc}).")
                continue
            if item["source_pcm"]["truncated"]:
                warnings.append(f"{item['name']}: demasiados picos. La lista de posiciones es parcial.")
        metrics["preview_pcm"] = scan_pcm(work / preview.name)
        if metrics["preview_pcm"]["full_scale_samples"]:
            raise ValueError("La mezcla previa alcanza el máximo digital. Baja los niveles antes de masterizar.")
        measurement, final = _master(work / preview.name, work / "master.wav", profile)
        metrics["master_pcm"] = verify_master(work / "master.wav", final.true_peak_dbtp, profile.true_peak_dbtp)
        metrics["source_peaks"] = locate_peaks(tracks, plan, edits, work / "master.wav")
        if metrics["source_peaks"]:
            warnings.append("Hay picos en las tomas. Escúchalos en Comparar antes de corregir.")
        stream = probe_audio_stream(work / "master.wav")
        if (abs(stream.duration_seconds - duration) > 0.05 or stream.sample_rate_hz != profile.sample_rate_hz
                or stream.channels != (1 if profile.channel_mode == "mono" else 2)):
            raise ValueError("El WAV difiere de la duracion o el formato esperados. Revisa la fuente.")
        if metrics["longest_quiet_seconds"] >= 10 and not edits:
            warnings.append("Se detectaron al menos 10 segundos seguidos de nivel muy bajo.")
        for item in plan:
            if item["clipped_frames"] >= 3:
                warnings.append(f"{item['name']} tiene muestras cerca de 0 dBFS. Revisa posible saturacion.")
        if any(t["position_source"] in {"aiff", "bwf"} for t in tracks):
            warnings.append("Montaje por tiempos de grabacion. Comprueba los cortes frente a tu sesion.")
        if project.get("logic_selection"):
            warnings.append("Selección de medios de Logic confirmada manualmente. Verifica muteos y automatización.")
        if segments and any(t["role"] == "auto" and t["speech_segments"] for t in plan):
            warnings.append("Nivelación por segmentos en pistas Auto. Revisa la música y las voces superpuestas.")
        if video and restored:
            warnings.append("El WAV de video incluye los extremos de las tomas. Verifica las referencias antes de sincronizar.")
        status = "review" if warnings else "passed"
        report = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "render_mode": "speech_leveling" if process else "role_gain",
            "intensity": intensity if process else "off",
            "project_folder": str(folder), "before_path": str(destination / "before.wav"),
            "preview_mix_path": str(preview), "master_path": str(master),
            "profile": asdict(profile), "tracks": plan,
            "preview_measurement": asdict(replace(measurement, input_path=preview)),
            "final_measurement": asdict(replace(final, input_path=master)),
            "qc": {**metrics, "status": status, "warnings": warnings, "duration_seconds": stream.duration_seconds,
                   "expected_seconds": duration, "lufs_tolerance": 0.5, "channels": stream.channels,
                   "speech_adjustments": sum(len(t["speech_segments"]) +
                                            sum(g != 0 for _, g in t.get("ride", [])) for t in plan)},
        }
        if any(c["reason"] == "clap" for c in edits):
            report["caption"] = "Margen adaptativo"
        if video:
            video_duration = metrics["source_duration_seconds"]
            video_metrics = metrics
            start = 0
            if restored or edits:
                video_input = work / "continuous.wav"
                if restored:
                    video_input, video_duration, start, video_metrics = continuous_mix(
                        work / "video-mix", restored, profile, process, bus_trim_db)
                    continuous_peak = max(video_metrics["block_peaks"], key=lambda p: p["dbfs"], default=None)
                print("[stage:video] Verificando máster de video sin cortes", flush=True)
                _, video_final = _master(video_input, work / "video.wav", profile)
                video_stream = probe_audio_stream(work / "video.wav")
                if (abs(video_stream.duration_seconds - video_duration) > .001
                        or video_stream.channels != stream.channels or video_stream.sample_rate_hz != stream.sample_rate_hz):
                    raise ValueError("El WAV de video no conserva la duración o el formato esperados.")
            else:
                video_final = final
                shutil.copyfile(work / "master.wav", work / "video.wav")
            report["video"] = {"duration_seconds": video_duration, "montage_start_seconds": start,
                               "source_peaks": locate_peaks(restored[0] if restored else tracks, plan, [],
                                                            work / "video.wav"),
                               "bus_trim_db": video_metrics["bus_trim_db"], "max_block_peak": continuous_peak,
                               "bus_trim_mode": video_metrics["bus_trim_mode"],
                               "untrimmed_peak_dbfs": video_metrics["untrimmed_peak_dbfs"],
                               "channel_pairs": video_metrics["channel_pairs"],
                               "master_pcm": verify_master(work / "video.wav", video_final.true_peak_dbtp,
                                                           profile.true_peak_dbtp),
                               "cuts": [], "final_measurement": asdict(replace(video_final, input_path=video_path))}
            if report["video"]["source_peaks"] and not metrics["source_peaks"]:
                warnings.append("Hay picos en tomas que solo se conservan en el video.")
                report["qc"]["status"] = status = "review"
        (work / report_path.name).write_text(json.dumps(report, indent=2, allow_nan=False, default=str), encoding="utf-8")
        _validate_sources(folder, project)
        if destination != folder:
            destination.mkdir()
        master.parent.mkdir(parents=True, exist_ok=True)
        if output_path:
            with master.open("xb") as out, (work / "master.wav").open("rb") as src:
                shutil.copyfileobj(src, out)
        else:
            _publish(work / "master.wav", master)
        for name in ("before.wav", "preview_mix.wav"):
            _publish(work / name, destination / name)
        if video_path:
            _publish(work / "video.wav", video_path)
        if stems:
            (work / "stems").rename(destination / "stems")
        _publish(work / report_path.name, report_path)
    if project_bounce:
        try:
            title = f"{project['project_name']} - {'Editado' if edits else 'Master'}"
            if video:
                title = f"{project['project_name']} - Plataformas"
            delivery_path = deliver(master, Path(project["source_folder"]), title)
            report["delivery_path"] = str(delivery_path)
            if video_path:
                video_delivery = deliver(video_path, Path(project["source_folder"]), f"{project['project_name']} - Video")
                report["video"]["delivery_path"] = str(video_delivery)
            with TemporaryDirectory(dir=destination) as tmp:
                updated = Path(tmp) / report_path.name
                updated.write_text(json.dumps(report, indent=2, allow_nan=False, default=str), encoding="utf-8")
                updated.replace(report_path)
        except (ValueError, OSError) as exc:
            partial = f" Plataformas ya está en {delivery_path}." if delivery_path and not video_delivery else ""
            raise AudioFolderProjectError(
                f"El máster se conserva en {master}.{partial} Falló la entrega en bounce-auto: {exc}"
            ) from exc
    return AudioFolderRenderSummary(folder, preview, master, report_path, len(tracks), profile.integrated_lufs,
                                    final.integrated_lufs, final.true_peak_dbtp, status, tuple(warnings), delivery_path,
                                    video_path, video_delivery)
