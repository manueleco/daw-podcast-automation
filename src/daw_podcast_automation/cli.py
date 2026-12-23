from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .analyze import AnalyzeTrackError, AnalyzeTrackSummary, analyze_track
from .audio import LoudnessError, LoudnessMeasurement, correct_loudness, measure_loudness
from .audio_folder_project import (
    AudioFolderConfigSummary,
    AudioFolderProjectError,
    AudioFolderProjectSummary,
    build_audio_folder_project,
    inspect_folder,
    init_audio_folder_config,
)
from .audio_folder_render import AudioFolderRenderSummary, render_audio_folder_master
from .batch import run_batch
from .delivery import deliver
from .clipping import verify_master
from .essentia_analyze import (
    CompareBackendsSummary,
    EssentiaAnalyzeError,
    EssentiaAnalyzeSummary,
    compare_analysis_backends,
    essentia_analyze_track,
)
from .fs import LogicProjectCopyError, copy_logic_project
from .logic import (
    BounceRequest,
    LogicAutomationError,
    MarkerCreateRequest,
    bounce_project,
    create_named_marker_at_playhead,
    open_marker_list,
    open_project_in_logic,
)
from .prepare import prepare_voice_tracks
from .profiles import get_profile
from .runtime_logs import (
    ERROR_LOG_PATH,
    append_error_log,
    append_general_log,
    append_path_log,
    create_session_log_path,
    log_exception,
)
from .workflow import build_run_plan, discover_logic_projects, get_logic_project_container, resolve_logic_project_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="daw-podcast-automation",
        description="Base CLI para automatizar un flujo de podcast alrededor de Logic Pro.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan = subparsers.add_parser("scan", help="Busca proyectos de Logic Pro.")
    scan.add_argument("--root", type=Path, required=True, help="Ruta a escanear.")

    inspect = subparsers.add_parser("inspect-episode", help="Inspección de solo lectura en JSON.")
    inspect.add_argument("--source", type=Path, required=True)
    inspect.add_argument("--config", type=Path)
    inspect.add_argument("--sync-marks", action="store_true", help="Busca posibles palmadas sin recortar.")

    audit = subparsers.add_parser("audit-sources", help="Contrasta los picos de Logic con las revisiones en JSON.")
    audit.add_argument("--source", type=Path, required=True, help="Paquete .logicx o carpeta del proyecto.")
    audit.add_argument("--review", type=Path, required=True, action="append",
                       help="Carpeta con render_report.json. Incluye una revisión sin cortes.")

    performance = subparsers.add_parser("export-performance", help="Exporta una interpretación y sus pistas para Logic.")
    performance.add_argument("--plan", type=Path, required=True, help="Tramo, referencia y pistas en JSON.")
    performance.add_argument("--output", type=Path, required=True, help="Carpeta nueva, fuera de Logic.")

    sync = subparsers.add_parser("export-sync", help="Aplica cortes sin perder las marcas de sincronía.")
    sync.add_argument("--input", type=Path, required=True, help="WAV continuo de video.")
    sync.add_argument("--cuts", type=Path, required=True, help="JSON de intervalos a quitar, en tiempo de video.")
    sync.add_argument("--mark", type=float, action="append", required=True, help="Tiempo de una palmada en segundos.")
    sync.add_argument("--output", type=Path, required=True)

    profile = subparsers.add_parser("profile", help="Muestra un perfil disponible.")
    profile.add_argument("--name", required=True, help="Nombre del perfil.")

    plan = subparsers.add_parser("plan", help="Genera un plan de ejecucion para un proyecto.")
    plan.add_argument("--source", type=Path, required=True, help="Proyecto fuente de Logic.")
    plan.add_argument("--profile", default="podcast-stereo", help="Perfil a usar.")
    plan.add_argument(
        "--output-root",
        type=Path,
        help="Directorio donde vivira la copia de trabajo.",
    )

    measure = subparsers.add_parser("measure", help="Mide loudness de un bounce.")
    measure.add_argument("--input", type=Path, required=True, help="Archivo de audio.")
    measure.add_argument("--profile", default="podcast-stereo", help="Perfil a usar.")
    measure.add_argument("--dual-mono", action="store_true", help="Trata mono como dual mono.")

    correct = subparsers.add_parser("correct", help="Corrige loudness de un bounce.")
    correct.add_argument("--input", type=Path, required=True, help="Archivo de entrada.")
    correct.add_argument("--output", type=Path, required=True, help="Archivo corregido.")
    correct.add_argument("--profile", default="podcast-stereo", help="Perfil a usar.")
    correct.add_argument("--dual-mono", action="store_true", help="Trata mono como dual mono.")

    logic_open = subparsers.add_parser("logic-open", help="Abre un proyecto en Logic Pro.")
    logic_open.add_argument("--source", type=Path, required=True, help="Proyecto de Logic.")
    logic_open.add_argument(
        "--wait-seconds",
        type=float,
        default=6.0,
        help="Tiempo de espera tras abrir Logic.",
    )

    logic_bounce = subparsers.add_parser(
        "logic-bounce",
        help="Abre un proyecto en Logic y dispara un bounce automatizado.",
    )
    logic_bounce.add_argument("--source", type=Path, required=True, help="Proyecto de Logic.")
    logic_bounce.add_argument("--output", type=Path, required=True, help="Bounce de salida.")
    logic_bounce.add_argument(
        "--wait-seconds",
        type=float,
        default=6.0,
        help="Tiempo de espera tras abrir Logic.",
    )
    logic_bounce.add_argument(
        "--timeout-seconds",
        type=int,
        default=900,
        help="Timeout para esperar el archivo bounce.",
    )

    logic_marker_list = subparsers.add_parser(
        "logic-marker-list",
        help="Abre el Marker List de un proyecto en Logic Pro.",
    )
    logic_marker_list.add_argument("--source", type=Path, required=True, help="Proyecto de Logic.")
    logic_marker_list.add_argument(
        "--wait-seconds",
        type=float,
        default=6.0,
        help="Tiempo de espera tras abrir Logic.",
    )

    logic_marker_create = subparsers.add_parser(
        "logic-marker-create",
        help="Crea y nombra un marker en la posicion actual del playhead.",
    )
    logic_marker_create.add_argument("--source", type=Path, required=True, help="Proyecto de Logic.")
    logic_marker_create.add_argument("--name", required=True, help="Nombre del marker.")
    logic_marker_create.add_argument(
        "--wait-seconds",
        type=float,
        default=6.0,
        help="Tiempo de espera tras abrir Logic.",
    )

    run = subparsers.add_parser(
        "run",
        help="Copia proyecto, genera bounce, mide y corrige loudness.",
    )
    run.add_argument("--source", type=Path, required=True, help="Proyecto fuente de Logic.")
    run.add_argument("--profile", default="podcast-stereo", help="Perfil a usar.")
    run.add_argument(
        "--output-root",
        type=Path,
        help="Directorio donde viviran copia, bounce y salida final.",
    )
    run.add_argument(
        "--wait-seconds",
        type=float,
        default=6.0,
        help="Tiempo de espera tras abrir Logic.",
    )
    run.add_argument(
        "--timeout-seconds",
        type=int,
        default=900,
        help="Timeout para esperar el bounce.",
    )
    run.add_argument("--dual-mono", action="store_true", help="Trata mono como dual mono.")
    run.add_argument("--project-bounce", action="store_true", help="Entrega el bounce y el master en bounce-auto.")
    run.add_argument(
        "--source-is-copy",
        action="store_true",
        help=argparse.SUPPRESS,
    )

    prepare_mix = subparsers.add_parser(
        "prepare-mix",
        help="Clona proyecto y aplica ganancia base a archivos de voz antes del bounce.",
    )
    prepare_mix.add_argument("--source", type=Path, required=True, help="Proyecto fuente de Logic.")
    prepare_mix.add_argument("--profile", default="podcast-stereo", help="Perfil a usar.")
    prepare_mix.add_argument(
        "--output-root",
        type=Path,
        help="Directorio donde vivira la copia de trabajo.",
    )
    prepare_mix.add_argument(
        "--open-in-logic",
        action="store_true",
        help="Abre la copia resultante en Logic Pro al terminar.",
    )
    prepare_mix.add_argument(
        "--source-is-copy",
        action="store_true",
        help=argparse.SUPPRESS,
    )

    final_master = subparsers.add_parser(
        "final-master",
        help="Mide y corrige el bounce final para entrega.",
    )
    final_master.add_argument("--input", type=Path, required=True, help="Bounce final de entrada.")
    final_master.add_argument("--output", type=Path, required=True, help="Master final corregido.")
    final_master.add_argument("--profile", default="podcast-stereo", help="Perfil a usar.")
    final_master.add_argument("--dual-mono", action="store_true", help="Trata mono como dual mono.")

    analyze_track_cmd = subparsers.add_parser(
        "analyze-track",
        help="Analiza un audio por ventanas con RMS, short-term loudness y clasificacion por contenido.",
    )
    analyze_track_cmd.add_argument("--input", type=Path, required=True, help="Archivo de audio.")
    analyze_track_cmd.add_argument("--report", type=Path, help="Ruta del JSON de salida.")
    analyze_track_cmd.add_argument("--profile", default="podcast-stereo", help="Perfil a usar.")
    analyze_track_cmd.add_argument(
        "--window-seconds",
        type=float,
        default=0.25,
        help="Tamano de ventana para el analisis.",
    )
    analyze_track_cmd.add_argument(
        "--delta-db",
        type=float,
        default=6.0,
        help="Desviacion en dB sobre la referencia para marcar una ventana.",
    )
    analyze_track_cmd.add_argument(
        "--silence-top-db",
        type=float,
        default=35.0,
        help="Threshold para ignorar silencio de fondo.",
    )
    analyze_track_cmd.add_argument(
        "--min-segment-seconds",
        type=float,
        default=1.0,
        help="Duracion minima para consolidar segmentos y marcadores.",
    )
    analyze_track_cmd.add_argument(
        "--max-gain-db",
        type=float,
        default=6.0,
        help="Limite maximo de ganancia sugerida por segmento.",
    )

    essentia_track_cmd = subparsers.add_parser(
        "essentia-analyze-track",
        help="Analiza un audio con Essentia para RMS, envelope, EBU short-term y QC.",
    )
    essentia_track_cmd.add_argument("--input", type=Path, required=True, help="Archivo de audio.")
    essentia_track_cmd.add_argument("--report", type=Path, help="Ruta del JSON de salida.")
    essentia_track_cmd.add_argument("--profile", default="podcast-stereo", help="Perfil a usar.")
    essentia_track_cmd.add_argument(
        "--window-seconds",
        type=float,
        default=0.25,
        help="Tamano de ventana para el analisis.",
    )
    essentia_track_cmd.add_argument(
        "--delta-db",
        type=float,
        default=6.0,
        help="Desviacion en dB sobre la referencia para marcar una ventana.",
    )
    essentia_track_cmd.add_argument(
        "--silence-top-db",
        type=float,
        default=35.0,
        help="Threshold para ignorar silencio de fondo.",
    )
    essentia_track_cmd.add_argument(
        "--max-gain-db",
        type=float,
        default=6.0,
        help="Limite maximo de ganancia sugerida por ventana.",
    )

    compare_backends_cmd = subparsers.add_parser(
        "compare-analysis-backends",
        help="Compara el backend actual de analisis contra la capa opcional de Essentia.",
    )
    compare_backends_cmd.add_argument("--input", type=Path, required=True, help="Archivo de audio.")
    compare_backends_cmd.add_argument("--profile", default="podcast-stereo", help="Perfil a usar.")
    compare_backends_cmd.add_argument("--current-report", type=Path, help="JSON del backend actual.")
    compare_backends_cmd.add_argument("--essentia-report", type=Path, help="JSON del backend Essentia.")
    compare_backends_cmd.add_argument("--comparison-report", type=Path, help="JSON consolidado de comparacion.")
    compare_backends_cmd.add_argument(
        "--window-seconds",
        type=float,
        default=0.25,
        help="Tamano de ventana para ambos backends.",
    )
    compare_backends_cmd.add_argument(
        "--delta-db",
        type=float,
        default=6.0,
        help="Desviacion en dB sobre la referencia para marcar una ventana.",
    )
    compare_backends_cmd.add_argument(
        "--silence-top-db",
        type=float,
        default=35.0,
        help="Threshold para ignorar silencio de fondo.",
    )
    compare_backends_cmd.add_argument(
        "--min-segment-seconds",
        type=float,
        default=1.0,
        help="Duracion minima para consolidar segmentos del backend actual.",
    )
    compare_backends_cmd.add_argument(
        "--max-gain-db",
        type=float,
        default=6.0,
        help="Limite maximo de ganancia sugerida.",
    )

    audio_folder_init = subparsers.add_parser(
        "audio-folder-init",
        help="Genera un config JSON editable para una carpeta de audios.",
    )
    audio_folder_init.add_argument("--source", type=Path, required=True, help="Carpeta con audios.")
    audio_folder_init.add_argument("--output", type=Path, help="Ruta del config JSON.")
    audio_folder_init.add_argument("--project-name", help="Nombre visible del proyecto.")

    audio_folder_project = subparsers.add_parser(
        "audio-folder-project",
        help="Crea un review project con analisis, timestamps ordenados y automation draft.",
    )
    audio_folder_project.add_argument("--source", type=Path, required=True, help="Carpeta con audios.")
    audio_folder_project.add_argument("--config", type=Path, help="Config JSON de canales.")
    audio_folder_project.add_argument("--output-root", type=Path, help="Carpeta donde se crea el review project.")
    audio_folder_project.add_argument("--project-name", help="Nombre visible del proyecto.")
    audio_folder_project.add_argument("--profile", default="podcast-stereo", help="Perfil a usar.")
    audio_folder_project.add_argument(
        "--window-seconds",
        type=float,
        default=0.25,
        help="Tamano de ventana para el analisis.",
    )
    audio_folder_project.add_argument(
        "--delta-db",
        type=float,
        default=6.0,
        help="Desviacion en dB sobre la referencia para marcar una ventana.",
    )
    audio_folder_project.add_argument(
        "--silence-top-db",
        type=float,
        default=35.0,
        help="Threshold para ignorar silencio de fondo.",
    )
    audio_folder_project.add_argument(
        "--min-segment-seconds",
        type=float,
        default=1.0,
        help="Duracion minima para consolidar segmentos.",
    )
    audio_folder_project.add_argument(
        "--max-gain-db",
        type=float,
        default=6.0,
        help="Limite maximo de ganancia sugerida.",
    )
    audio_folder_project.add_argument(
        "--max-tracks",
        type=int,
        help="Limita tracks analizados para pruebas cortas.",
    )
    audio_folder_project.add_argument(
        "--marker-gap-seconds",
        type=float,
        default=8.0,
        help="Separacion maxima para consolidar markers de review.",
    )
    audio_folder_project.add_argument(
        "--min-review-marker-seconds",
        type=float,
        default=2.0,
        help="Duracion minima de markers consolidados.",
    )

    audio_folder_render = subparsers.add_parser(
        "audio-folder-render",
        help="Genera preview_mix.wav y master.wav desde un review project.",
    )
    audio_folder_render.add_argument("--project", type=Path, required=True, help="Carpeta del review project o audio_project.json.")
    audio_folder_render.add_argument("--output", type=Path, help="Ruta opcional del master WAV.")
    audio_folder_render.add_argument("--profile", default=None, help="Perfil a usar. Por defecto usa el del project.")
    audio_folder_render.add_argument("--stems", action="store_true", help="Exporta WAVs alineados por archivo.")
    audio_folder_render.add_argument("--no-processing", action="store_true", help="Solo ganancia por rol y master.")
    audio_folder_render.add_argument("--shorten-silence", action="store_true", help="Acorta pausas comunes de 5 s o mas.")
    audio_folder_render.add_argument("--auto-claps", action="store_true",
                                     help="Recorta las palmadas de los extremos solo en plataformas.")
    audio_folder_render.add_argument("--cuts", type=Path, help="JSON de cortes [[inicio, fin]] en segundos de montaje.")
    audio_folder_render.add_argument("--instrument", type=Path, help="Instrumento MIDI exportado como audio desde Logic.")
    audio_folder_render.add_argument("--instrument-start", type=float, default=0.0)
    audio_folder_render.add_argument("--instrument-gain", type=float, default=0.0)

    batch = subparsers.add_parser("audio-folder-batch", help="Procesa varios episodios en serie.")
    batch.add_argument("--source", type=Path, action="append", required=True, help="Repite por episodio o revision.")
    batch.add_argument("--output-root", type=Path)
    batch.add_argument("--profile", default="podcast-stereo")
    batch.add_argument("--stems", action="store_true")
    batch.add_argument("--no-processing", action="store_true")
    batch.add_argument("--shorten-silence", action="store_true")
    for sub in (batch, audio_folder_render):
        sub.add_argument("--video", action="store_true", help="Añade un WAV continuo para sincronizar video.")
        sub.add_argument("--intensity", choices=["natural", "balanced", "intensive", "segments"],
                         default="balanced", help="segments usa el borrador de voz también en pistas Auto.")
        sub.add_argument("--project-bounce", action="store_true", help="Entrega el master en bounce-auto.")
    return parser


def cmd_scan(root: Path) -> int:
    projects = discover_logic_projects(root)
    if not projects:
        print("No se encontraron proyectos de Logic.")
        return 0

    for project in projects:
        print(f"{project.kind:7}  {project.path}")
    return 0


def cmd_profile(name: str) -> int:
    profile = get_profile(name)
    print(f"name: {profile.name}")
    print(f"integrated_lufs: {profile.integrated_lufs}")
    print(f"true_peak_dbtp: {profile.true_peak_dbtp}")
    print(f"sample_rate_hz: {profile.sample_rate_hz}")
    print(f"channel_mode: {profile.channel_mode}")
    print(f"export_format: {profile.export_format}")
    for note in profile.notes:
        print(f"note: {note}")
    return 0


def cmd_plan(source: Path, profile_name: str, output_root: Path | None) -> int:
    profile = get_profile(profile_name)
    plan = build_run_plan(source_project=source, profile=profile, output_root=output_root)

    print(f"source_project: {plan.source_project}")
    print(f"working_copy: {plan.working_copy}")
    print(f"profile_name: {plan.profile_name}")
    print(f"target_integrated_lufs: {plan.target_integrated_lufs}")
    print(f"target_true_peak_dbtp: {plan.target_true_peak_dbtp}")
    print("steps:")
    for index, step in enumerate(plan.steps, start=1):
        print(f"  {index}. {step}")
    return 0


def cmd_measure(input_path: Path, profile_name: str, dual_mono: bool) -> int:
    profile = get_profile(profile_name)
    measurement = measure_loudness(input_path, profile, dual_mono=dual_mono)
    _print_measurement(measurement)
    return 0


def _check_master_pcm(path, measurement, profile):
    try:
        check = verify_master(path, measurement.true_peak_dbtp, profile.true_peak_dbtp)
    except ImportError as exc:
        raise ValueError("Para verificar el WAV instala las dependencias de análisis: pip install '.[analysis]'") from exc
    print(f"full_scale_samples: {check['full_scale_samples']}")


def cmd_correct(input_path: Path, output_path: Path, profile_name: str, dual_mono: bool) -> int:
    profile = get_profile(profile_name)
    measurement = measure_loudness(input_path, profile, dual_mono=dual_mono)
    corrected = correct_loudness(
        input_path=input_path,
        output_path=output_path,
        profile=profile,
        measurement=measurement,
        dual_mono=dual_mono,
        sample_rate_hz=profile.sample_rate_hz,
        channel_mode=profile.channel_mode,
    )
    final_measurement = measure_loudness(corrected, profile, dual_mono=dual_mono)
    if corrected.suffix.lower() == ".wav":
        _check_master_pcm(corrected, final_measurement, profile)
    print(f"corrected_output: {corrected}")
    _print_measurement(final_measurement)
    return 0


def cmd_logic_open(source: Path, wait_seconds: float) -> int:
    opened = open_project_in_logic(source, wait_seconds=wait_seconds)
    print(f"opened_project: {opened}")
    return 0


def cmd_logic_bounce(source: Path, output: Path, wait_seconds: float, timeout_seconds: int) -> int:
    bounced = bounce_project(
        BounceRequest(
            project_path=source,
            output_path=output,
            open_wait_seconds=wait_seconds,
            timeout_seconds=timeout_seconds,
        )
    )
    print(f"bounce_output: {bounced}")
    return 0


def cmd_logic_marker_list(source: Path, wait_seconds: float) -> int:
    opened = open_marker_list(source, wait_seconds=wait_seconds)
    print(f"opened_marker_list_for: {opened}")
    return 0


def cmd_logic_marker_create(source: Path, name: str, wait_seconds: float) -> int:
    created = create_named_marker_at_playhead(
        MarkerCreateRequest(
            project_path=source,
            name=name,
            open_wait_seconds=wait_seconds,
        )
    )
    print(f"created_marker: {created}")
    return 0


def _working_copy(source, profile, output_root, source_is_copy):
    resolved = resolve_logic_project_path(source)
    if source_is_copy:
        folder = get_logic_project_container(resolved)
        if (os.environ.get("LPA_WORKING_COPY") != str(folder) or not output_root
                or folder.parent != output_root.expanduser().resolve()):
            raise ValueError("La copia previa es interna de la app. Ejecuta sin --source-is-copy.")
        _emit_stage("prepare-mix", "Usando copia de trabajo existente")
        return folder
    plan = build_run_plan(source_project=resolved, profile=profile, output_root=output_root)
    _emit_stage("prepare-mix", "Clonando proyecto")
    return copy_logic_project(plan.source_project, plan.working_copy)


def cmd_run(
    source: Path,
    profile_name: str,
    output_root: Path | None,
    wait_seconds: float,
    timeout_seconds: int,
    dual_mono: bool,
    source_is_copy: bool = False,
    project_bounce: bool = False,
) -> int:
    profile = get_profile(profile_name)
    working_copy = _working_copy(source, profile, output_root, source_is_copy)
    _emit_stage("prepare-mix", "Aplicando ganancia base a voces")
    prepare_summary = prepare_voice_tracks(working_copy, profile)

    bounce_path = working_copy.parent / f"{working_copy.stem}__bounce.{profile.export_format}"
    corrected_path = working_copy.parent / f"{working_copy.stem}__master.{profile.export_format}"

    print(f"prepare_mix_report: {prepare_summary.report_path}")
    print(f"prepare_mix_voice_files: {prepare_summary.voice_files}")
    print(f"prepare_mix_adjusted_files: {prepare_summary.adjusted_files}")

    _emit_stage("plugin-setup", "Pendiente: insercion/configuracion automatica de plugins en Logic aun no implementada")
    _emit_stage("logic-bounce", "Generando bounce en Logic Pro")
    bounce_project(
        BounceRequest(
            project_path=working_copy,
            output_path=bounce_path,
            open_wait_seconds=wait_seconds,
            timeout_seconds=timeout_seconds,
        )
    )

    _emit_stage("final-master", "Midiendo bounce final")
    measurement = measure_loudness(bounce_path, profile, dual_mono=dual_mono)
    _emit_stage("final-master", "Corrigiendo master final")
    correct_loudness(
        input_path=bounce_path,
        output_path=corrected_path,
        profile=profile,
        measurement=measurement,
        dual_mono=dual_mono,
        sample_rate_hz=profile.sample_rate_hz,
        channel_mode=profile.channel_mode,
    )
    final_measurement = measure_loudness(corrected_path, profile, dual_mono=dual_mono)
    _check_master_pcm(corrected_path, final_measurement, profile)
    if project_bounce:
        root = (Path(os.environ["LPA_ORIGINAL_PROJECT"]) if source_is_copy
                else get_logic_project_container(resolve_logic_project_path(source)))
        print(f"delivery_path: {deliver(bounce_path, root, root.stem + ' - Bounce')}")
        print(f"delivery_path: {deliver(corrected_path, root, root.stem + ' - Master')}")

    print(f"working_copy: {working_copy}")
    print(f"bounce_output: {bounce_path}")
    print(f"corrected_output: {corrected_path}")
    _print_measurement(final_measurement)
    return 0


def cmd_prepare_mix(
    source: Path,
    profile_name: str,
    output_root: Path | None,
    open_in_logic: bool,
    source_is_copy: bool = False,
) -> int:
    profile = get_profile(profile_name)
    working_copy = _working_copy(source, profile, output_root, source_is_copy)
    _emit_stage("prepare-mix", "Aplicando ganancia base a voces")
    summary = prepare_voice_tracks(working_copy, profile)

    print(f"working_copy: {working_copy}")
    print(f"prepare_mix_report: {summary.report_path}")
    print(f"prepare_mix_analyzed_files: {summary.analyzed_files}")
    print(f"prepare_mix_voice_files: {summary.voice_files}")
    print(f"prepare_mix_adjusted_files: {summary.adjusted_files}")

    if open_in_logic:
        _emit_stage("prepare-mix", "Abriendo copia en Logic Pro")
        open_project_in_logic(working_copy)
        print(f"opened_project: {working_copy}")

    return 0


def cmd_final_master(input_path: Path, output_path: Path, profile_name: str, dual_mono: bool) -> int:
    _emit_stage("final-master", "Midiendo bounce final")
    result = cmd_correct(input_path, output_path, profile_name, dual_mono)
    return result


def cmd_analyze_track(
    input_path: Path,
    report_path: Path | None,
    profile_name: str,
    window_seconds: float,
    delta_db: float,
    silence_top_db: float,
    min_segment_seconds: float,
    max_gain_db: float,
) -> int:
    summary = analyze_track(
        input_path=input_path,
        report_path=report_path,
        profile_name=profile_name,
        window_seconds=window_seconds,
        delta_db=delta_db,
        silence_top_db=silence_top_db,
        min_segment_seconds=min_segment_seconds,
        max_gain_db=max_gain_db,
    )
    _print_analyze_summary(summary)
    return 0


def cmd_essentia_analyze_track(
    input_path: Path,
    report_path: Path | None,
    profile_name: str,
    window_seconds: float,
    delta_db: float,
    silence_top_db: float,
    max_gain_db: float,
) -> int:
    summary = essentia_analyze_track(
        input_path=input_path,
        report_path=report_path,
        profile_name=profile_name,
        window_seconds=window_seconds,
        delta_db=delta_db,
        silence_top_db=silence_top_db,
        max_gain_db=max_gain_db,
    )
    _print_essentia_summary(summary)
    return 0


def cmd_compare_analysis_backends(
    input_path: Path,
    profile_name: str,
    current_report_path: Path | None,
    essentia_report_path: Path | None,
    comparison_report_path: Path | None,
    window_seconds: float,
    delta_db: float,
    silence_top_db: float,
    min_segment_seconds: float,
    max_gain_db: float,
) -> int:
    summary = compare_analysis_backends(
        input_path=input_path,
        comparison_report_path=comparison_report_path,
        current_report_path=current_report_path,
        essentia_report_path=essentia_report_path,
        profile_name=profile_name,
        window_seconds=window_seconds,
        delta_db=delta_db,
        silence_top_db=silence_top_db,
        min_segment_seconds=min_segment_seconds,
        max_gain_db=max_gain_db,
    )
    _print_compare_summary(summary)
    return 0


def cmd_audio_folder_init(source: Path, output: Path | None, project_name: str | None) -> int:
    summary = init_audio_folder_config(
        source_folder=source,
        output_path=output,
        project_name=project_name,
    )
    _print_audio_folder_config_summary(summary)
    return 0


def cmd_audio_folder_project(
    source: Path,
    config: Path | None,
    output_root: Path | None,
    project_name: str | None,
    profile_name: str,
    window_seconds: float,
    delta_db: float,
    silence_top_db: float,
    min_segment_seconds: float,
    max_gain_db: float,
    max_tracks: int | None,
    marker_gap_seconds: float,
    min_review_marker_seconds: float,
) -> int:
    summary = build_audio_folder_project(
        source_folder=source,
        config_path=config,
        output_root=output_root,
        project_name=project_name,
        profile_name=profile_name,
        window_seconds=window_seconds,
        delta_db=delta_db,
        silence_top_db=silence_top_db,
        min_segment_seconds=min_segment_seconds,
        max_gain_db=max_gain_db,
        max_tracks=max_tracks,
        marker_gap_seconds=marker_gap_seconds,
        min_review_marker_seconds=min_review_marker_seconds,
    )
    _print_audio_folder_project_summary(summary)
    return 0


def cmd_audio_folder_render(project: Path, output: Path | None, profile_name: str | None,
                            stems: bool = False, process: bool = True, shorten=False, cuts=None,
                            project_bounce=False, **mix_options) -> int:
    summary = render_audio_folder_master(
        project_path=project,
        output_path=output,
        profile_name=profile_name,
        stems=stems,
        process=process,
        shorten=shorten, cuts=cuts, project_bounce=project_bounce, **mix_options,
    )
    _print_audio_folder_render_summary(summary)
    return 0


def _print_measurement(measurement: LoudnessMeasurement) -> None:
    print(f"input_path: {measurement.input_path}")
    print(f"integrated_lufs: {measurement.integrated_lufs}")
    print(f"loudness_range: {measurement.loudness_range}")
    print(f"true_peak_dbtp: {measurement.true_peak_dbtp}")
    print(f"threshold: {measurement.threshold}")
    print(f"target_offset: {measurement.target_offset}")
    if measurement.output_integrated_lufs is not None:
        print(f"predicted_output_lufs: {measurement.output_integrated_lufs}")
    if measurement.output_true_peak_dbtp is not None:
        print(f"predicted_output_true_peak_dbtp: {measurement.output_true_peak_dbtp}")
    if measurement.normalization_type:
        print(f"normalization_type: {measurement.normalization_type}")


def _emit_stage(stage_key: str, message: str) -> None:
    print(f"[stage:{stage_key}] {message}", flush=True)


def _print_analyze_summary(summary: AnalyzeTrackSummary) -> None:
    print(f"input_path: {summary.input_path}")
    print(f"sample_rate_hz: {summary.sample_rate_hz}")
    print(f"duration_seconds: {summary.duration_seconds}")
    print(f"integrated_lufs: {summary.integrated_lufs}")
    print(f"true_peak_dbtp: {summary.true_peak_dbtp}")
    print(f"reference_rms_dbfs: {summary.reference_rms_dbfs}")
    print(f"reference_short_term_lufs: {summary.reference_short_term_lufs}")
    print(f"active_window_count: {summary.active_window_count}")
    print(f"problematic_window_count: {summary.problematic_window_count}")
    print(f"speech_segment_count: {summary.speech_segment_count}")
    print(f"music_segment_count: {summary.music_segment_count}")
    print(f"marker_count: {summary.marker_count}")
    print(f"automation_point_count: {summary.automation_point_count}")
    print(f"report_path: {summary.report_path}")


def _print_essentia_summary(summary: EssentiaAnalyzeSummary) -> None:
    print(f"input_path: {summary.input_path}")
    print(f"sample_rate_hz: {summary.sample_rate_hz}")
    print(f"duration_seconds: {summary.duration_seconds}")
    print(f"integrated_lufs: {summary.integrated_lufs}")
    print(f"loudness_range: {summary.loudness_range}")
    print(f"true_peak_dbfs: {summary.true_peak_dbfs}")
    print(f"reference_rms_dbfs: {summary.reference_rms_dbfs}")
    print(f"reference_short_term_lufs: {summary.reference_short_term_lufs}")
    print(f"active_window_count: {summary.active_window_count}")
    print(f"problematic_window_count: {summary.problematic_window_count}")
    print(f"report_path: {summary.report_path}")


def _print_compare_summary(summary: CompareBackendsSummary) -> None:
    print(f"input_path: {summary.input_path}")
    print(f"current_report_path: {summary.current_report_path}")
    print(f"essentia_available: {summary.essentia_available}")
    if summary.essentia_report_path is not None:
        print(f"essentia_report_path: {summary.essentia_report_path}")
    if summary.installation_note:
        print(f"essentia_note: {summary.installation_note}")
    print(f"comparison_report_path: {summary.comparison_report_path}")
    print(f"recommended_role: {summary.recommended_role}")
    print(f"decision: {summary.decision}")


def _print_audio_folder_config_summary(summary: AudioFolderConfigSummary) -> None:
    print(f"source_folder: {summary.source_folder}")
    print(f"config_path: {summary.config_path}")
    print(f"track_count: {summary.track_count}")


def _print_audio_folder_project_summary(summary: AudioFolderProjectSummary) -> None:
    print(f"source_folder: {summary.source_folder}")
    print(f"project_folder: {summary.project_folder}")
    print(f"config_path: {summary.config_path}")
    print(f"project_json_path: {summary.project_json_path}")
    print(f"timeline_json_path: {summary.timeline_json_path}")
    print(f"timeline_csv_path: {summary.timeline_csv_path}")
    print(f"review_md_path: {summary.review_md_path}")
    print(f"track_count: {summary.track_count}")
    print(f"marker_count: {summary.marker_count}")
    print(f"review_marker_count: {summary.review_marker_count}")
    print(f"automation_point_count: {summary.automation_point_count}")


def _print_audio_folder_render_summary(summary: AudioFolderRenderSummary) -> None:
    if summary.video_path:
        print(f"video_path: {summary.video_path}")
    if summary.video_delivery_path:
        print(f"video_delivery_path: {summary.video_delivery_path}")
    print(f"project_folder: {summary.project_folder}")
    print(f"preview_mix_path: {summary.preview_mix_path}")
    print(f"master_path: {summary.master_path}")
    if summary.delivery_path:
        print(f"delivery_path: {summary.delivery_path}")
    print(f"render_report_path: {summary.render_report_path}")
    print(f"track_count: {summary.track_count}")
    print(f"target_integrated_lufs: {summary.target_integrated_lufs}")
    print(f"final_integrated_lufs: {summary.final_integrated_lufs}")
    print(f"final_true_peak_dbtp: {summary.final_true_peak_dbtp}")
    print(f"qc_status: {summary.qc_status}")
    for warning in summary.warnings:
        print(f"revision: {warning}")


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    session_log_path = create_session_log_path(f"cli-{args.command}")
    append_path_log(session_log_path, f"command={args.command}")
    append_path_log(session_log_path, f"argv={' '.join(sys.argv)}")
    append_general_log(f"[cli] command={args.command} | argv={' '.join(sys.argv)} | session_log={session_log_path}")

    try:
        if args.command == "inspect-episode":
            from .sync_marks import sync_marks
            layout = inspect_folder(args.source, args.config)
            result = {"schema_version": 1, "duration_seconds": layout["duration_seconds"],
                      "warning": layout["warning"], "logic": bool(layout["logic"]),
                      "tracks": [{k: t[k] for k in ("id", "role", "offset_seconds", "duration_seconds",
                                                    "trim_start_seconds", "trim_end_seconds", "position_source")}
                                 for t in layout["tracks"]]}
            if args.sync_marks:
                result["sync_candidates"] = sync_marks(layout["tracks"])
            print(json.dumps(result, allow_nan=False))
            return 0
        if args.command == "export-sync":
            from .sync_export import export_sync
            cuts = json.loads(args.cuts.read_text(encoding="utf-8"))
            print(json.dumps(export_sync(args.input, args.output, cuts, args.mark), allow_nan=False))
            return 0
        if args.command == "export-performance":
            from .performance import export_performance
            result = export_performance(args.plan, args.output)
            print(json.dumps(result, allow_nan=False))
            return 0
        if args.command == "audit-sources":
            from .sessions import SessionLibrary
            from .source_review import audit_reviews
            reports = [path.expanduser().resolve() / "render_report.json" for path in args.review]
            result = audit_reviews(args.source.expanduser().resolve(), reports, SessionLibrary().directory / "PeakReviews")
            print(json.dumps(result, allow_nan=False))
            return 0
        if args.command == "scan":
            return cmd_scan(args.root)
        if args.command == "profile":
            return cmd_profile(args.name)
        if args.command == "plan":
            return cmd_plan(args.source, args.profile, args.output_root)
        if args.command == "measure":
            return cmd_measure(args.input, args.profile, args.dual_mono)
        if args.command == "correct":
            return cmd_correct(args.input, args.output, args.profile, args.dual_mono)
        if args.command == "logic-open":
            return cmd_logic_open(args.source, args.wait_seconds)
        if args.command == "logic-bounce":
            return cmd_logic_bounce(args.source, args.output, args.wait_seconds, args.timeout_seconds)
        if args.command == "logic-marker-list":
            return cmd_logic_marker_list(args.source, args.wait_seconds)
        if args.command == "logic-marker-create":
            return cmd_logic_marker_create(args.source, args.name, args.wait_seconds)
        if args.command == "run":
            return cmd_run(
                source=args.source,
                profile_name=args.profile,
                output_root=args.output_root,
                wait_seconds=args.wait_seconds,
                timeout_seconds=args.timeout_seconds,
                dual_mono=args.dual_mono,
                source_is_copy=args.source_is_copy,
                project_bounce=args.project_bounce,
            )
        if args.command == "prepare-mix":
            return cmd_prepare_mix(
                args.source,
                args.profile,
                args.output_root,
                args.open_in_logic,
                source_is_copy=args.source_is_copy,
            )
        if args.command == "final-master":
            return cmd_final_master(args.input, args.output, args.profile, args.dual_mono)
        if args.command == "analyze-track":
            return cmd_analyze_track(
                args.input,
                args.report,
                args.profile,
                args.window_seconds,
                args.delta_db,
                args.silence_top_db,
                args.min_segment_seconds,
                args.max_gain_db,
            )
        if args.command == "essentia-analyze-track":
            return cmd_essentia_analyze_track(
                args.input,
                args.report,
                args.profile,
                args.window_seconds,
                args.delta_db,
                args.silence_top_db,
                args.max_gain_db,
            )
        if args.command == "compare-analysis-backends":
            return cmd_compare_analysis_backends(
                args.input,
                args.profile,
                args.current_report,
                args.essentia_report,
                args.comparison_report,
                args.window_seconds,
                args.delta_db,
                args.silence_top_db,
                args.min_segment_seconds,
                args.max_gain_db,
            )
        if args.command == "audio-folder-init":
            return cmd_audio_folder_init(args.source, args.output, args.project_name)
        if args.command == "audio-folder-project":
            return cmd_audio_folder_project(
                args.source,
                args.config,
                args.output_root,
                args.project_name,
                args.profile,
                args.window_seconds,
                args.delta_db,
                args.silence_top_db,
                args.min_segment_seconds,
                args.max_gain_db,
                args.max_tracks,
                args.marker_gap_seconds,
                args.min_review_marker_seconds,
            )
        if args.command == "audio-folder-batch":
            report, results = run_batch(args.source, output_root=args.output_root, profile_name=args.profile,
                                        stems=args.stems, process=not args.no_processing, shorten=args.shorten_silence,
                                        project_bounce=args.project_bounce, intensity=args.intensity, video=args.video)
            print(f"batch_report_path: {report}")
            print(f"completed: {sum(item['status'] != 'error' for item in results)}/{len(results)}")
            return int(any(item["status"] == "error" for item in results))
        if args.command == "audio-folder-render":
            cuts = json.loads(args.cuts.read_text(encoding="utf-8")) if args.cuts else []
            return cmd_audio_folder_render(args.project, args.output, args.profile, args.stems,
                                           not args.no_processing, args.shorten_silence, cuts, args.project_bounce,
                                           intensity=args.intensity, video=args.video, auto_claps=args.auto_claps,
                                           instrument=args.instrument,
                                           instrument_start=args.instrument_start, instrument_gain=args.instrument_gain)
    except KeyboardInterrupt:
        append_path_log(session_log_path, "cancelled")
        print("Proceso cancelado.", flush=True)
        return 130
    except (
        AnalyzeTrackError,
        AudioFolderProjectError,
        EssentiaAnalyzeError,
        LoudnessError,
        LogicAutomationError,
        LogicProjectCopyError,
        FileNotFoundError,
        FileExistsError,
        PermissionError,
        TimeoutError,
        OSError,
        ImportError,
        ValueError,
    ) as exc:
        append_path_log(session_log_path, f"error={exc}")
        append_error_log(f"[cli:{args.command}] {exc}")
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception:
        append_path_log(session_log_path, "error=unexpected_exception")
        log_exception(f"cli:{args.command}")
        print(f"error: Ocurrio un fallo inesperado. Revisa {ERROR_LOG_PATH}.", file=sys.stderr)
        return 1

    parser.error(f"Comando no soportado: {args.command}")
    return 2
