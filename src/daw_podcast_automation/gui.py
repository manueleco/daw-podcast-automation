from __future__ import annotations

import base64
import json
import math
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

try:
    import webview  # type: ignore
except ModuleNotFoundError as exc:  # pragma: no cover - runtime dependency
    raise SystemExit(
        "Falta la dependencia de UI. Instala con: .venv/bin/python -m pip install pywebview"
    ) from exc

from .runtime_logs import (
    ERROR_LOG_PATH,
    GENERAL_LOG_PATH,
    append_error_log,
    append_general_log,
    append_path_log,
    create_session_log_path,
)
from .paths import DEFAULT_OUTPUT_ROOT
from .audio import resolve_media_tool
from .audio_folder_project import inspect_folder
from .audio_folder_render import load_project
from .fs import copy_logic_project
from .profiles import get_profile
from .playback import Transport
from .sessions import SessionLibrary
from .review_audio import master_file, waveform, timeline_id, review_levels
from .workflow import build_run_plan

REPO_ROOT = Path(__file__).resolve().parents[2]
ASSETS_ROOT = Path(__file__).resolve().parent / "gui_assets"


class AppBridge:
    def __init__(self) -> None:
        self.window: webview.Window | None = None
        self.process: subprocess.Popen[str] | None = None
        self.session_log_path: Path | None = None
        self.lock = threading.Lock()
        self.cancellable = False
        self.cancelled = False
        self._transport = Transport()
        self._sessions = SessionLibrary()

    def list_sessions(self, session: str = "") -> list[dict]:
        return self._sessions.entries(session)

    def save_session(self, title: str, notes: str, workspace: dict, session: str, base: int) -> dict:
        return self._sessions.save(title, notes, workspace, session, base)

    def read_session(self, session: str, revision: int) -> dict:
        return self._sessions.read(session, revision)

    def playback(self, command: dict) -> dict:
        return self._transport.control(**command)

    def inspect_audio(self, source: str, config: str = "") -> dict:
        if not source.strip():
            raise ValueError("Elige la carpeta de audios.")
        result = inspect_folder(Path(source), Path(config) if config else None)
        if result.get("logic"):
            result["logic"].pop("snapshot", None)
        return result

    def logic_tracks(self, source: str = "") -> dict:
        from .logic_tracks import live_tracks
        return live_tracks(source)

    def audit_sources(self, project: str, reports: list[str]) -> list[dict]:
        from .source_review import audit_reviews
        return audit_reviews(Path(project).expanduser().resolve(), [Path(p).resolve() for p in reports],
                             self._sessions.directory / "PeakReviews")

    def find_sync_marks(self, source: str, config: str, ids: list[str]) -> dict:
        from .sync_marks import sync_marks
        layout = inspect_folder(Path(source), Path(config) if config else None)
        tracks = [t for t in layout["tracks"] if t["id"] in ids]
        if len(tracks) != len(ids):
            raise ValueError("Cambió la selección. Vuelve a leer las tomas.")
        return sync_marks(tracks, corroborate=True)

    def logic_snapshot(self, source: str) -> str:
        from .audio_folder_project import _logic_selection
        info = _logic_selection(Path(source).expanduser().resolve())
        if not info or "snapshot" not in info:
            return ""
        path = Path(info["snapshot"])
        if path.is_symlink() or path.stat().st_size > 8_000_000:
            return ""
        return base64.b64encode(path.read_bytes()).decode("ascii")

    def read_review(self, project: str, latest: bool = True) -> dict:
        append_general_log("[review] Leyendo revisión.")
        selection = Path(project).expanduser().resolve()
        render = selection.name.startswith("render-") and (selection / "render_report.json").is_file()
        nested = render and not (selection / "audio_project.json").is_file()
        folder, data = load_project(selection.parent if nested else selection)
        markers = json.loads((folder / "review_markers.json").read_text(encoding="utf-8"))["markers"]
        reports = list(folder.glob("render_report.json"))
        if latest or not reports:
            reports.extend(folder.glob("render-*/render_report.json"))
        if render:
            reports = [selection / "render_report.json"]
        result = {"duration": data["timeline"]["duration_seconds"], "markers": markers,
                  "name": data.get("project_name") or folder.name, "folder": str(folder),
                  "original": data["timeline"]["duration_seconds"], "timeline": timeline_id(data),
                  "tracks": len(data["tracks"]), "profile": data["profile"]["name"], "report": ""}
        if reports:
            from .source_review import read_audit
            path = max(reports, key=lambda p: p.stat().st_mtime_ns)
            result["audit"] = read_audit(path, self._sessions.directory / "PeakReviews")
            report = json.loads(path.read_text(encoding="utf-8"))
            qc = report["qc"]
            result.update(report=str(path), profile=report["profile"]["name"], qc=qc,
                          duration=qc["duration_seconds"], markers=qc.pop("edited_markers", markers),
                          delivery=report.get("delivery_path", ""),
                          tracks=len(report.get("tracks", data["tracks"])), intensity=report.get("intensity", ""),
                          version=report.get("version", ""),
                          caption=report.get("caption", ""),
                          ceiling=report["profile"].get("true_peak_dbtp", -1),
                          instruments=[t["name"] for t in report.get("tracks", []) if t.get("role") == "instrument"],
                          level=report["final_measurement"]["integrated_lufs"],
                          peak=report["final_measurement"]["true_peak_dbtp"])
        result["markers"] = [
            [m["start_seconds"], m["label"], m.get("track_name", "")] for m in result["markers"]
        ]
        append_general_log(f"[review] Cargada: {len(result['markers'])} marcadores.")
        return result

    def review_waveform(self, report: str) -> list[int]:
        return waveform(master_file(Path(report).resolve()), bins=65536)

    def cut_review(self, report: str, start: float, end: float, keep: bool) -> str:
        from .editor import cut_master

        with self.lock:
            if self.process is not None:
                raise ValueError("Espera a que termine el proceso en curso.")
            path = cut_master(Path(report).resolve(), start, end, keep)
        append_general_log("[review] Recorte guardado en una versión independiente.")
        return str(path)

    def review_levels(self, report: str) -> dict:
        return review_levels(Path(report).resolve())

    def export_selection(self, report: str, reference: str, destination: str, mode: str,
                         start: float, end: float | None, keep_silence: bool) -> dict:
        from .review_export import export_selection

        with self.lock:
            if self.process is not None or not destination:
                raise ValueError("Espera al proceso actual y elige una carpeta de salida.")
            result = export_selection(Path(report).resolve(), Path(reference).resolve() if reference else None,
                                      Path(destination).resolve(), mode, start, end, keep_silence)
        append_general_log(f"[review] Exportación local: {mode}. {result['summary']}")
        return result

    def audition(self, report: str, seconds: float) -> dict:
        path = Path(report).resolve()
        if path.name != "render_report.json" or not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Selecciona una mezcla y una posicion validas.")
        import io
        import wave

        import numpy as np

        clips = {}
        for key in ("before", "master"):
            wav = master_file(path) if key == "master" else path.parent / "before.wav"
            command = [resolve_media_tool("ffmpeg"), "-nostdin", "-v", "error", "-ss", str(seconds),
                       "-i", str(wav), "-t", "15", "-ac", "2", "-ar", "44100", "-f", "f32le", "-"]
            clip = subprocess.run(command, capture_output=True, timeout=30)
            if clip.returncode or not clip.stdout:
                raise ValueError(f"No se pudo leer {wav.name}. Comprueba la carpeta de la mezcla.")
            clips[key] = np.frombuffer(clip.stdout, dtype="<f4")

        # Match short excerpts by RMS, without boosting silence or clipping either side.
        rms = {k: float(np.sqrt(np.mean(x ** 2))) for k, x in clips.items()}
        target = min([0.08] + [0.89 * rms[k] / max(float(np.max(np.abs(x))), 1e-8)
                               for k, x in clips.items() if rms[k] > 1e-5])
        result = {}
        for key, x in clips.items():
            factor = min(32.0, target / rms[key]) if rms[key] > 1e-5 else 1.0
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as stream:
                stream.setparams((2, 2, 44100, 0, "NONE", ""))
                stream.writeframes((np.clip(x * factor, -1, 1) * 32767).astype("<i2").tobytes())
            result[key] = base64.b64encode(buffer.getvalue()).decode("ascii")
        return result

    def pick_episodes(self) -> list[str]:
        self._require_window()
        folders = self.window.create_file_dialog(webview.FOLDER_DIALOG, allow_multiple=True)
        return [str(folder) for folder in folders or ()]

    def batch_audio(self, payload: dict) -> dict:
        sources = payload.get("sources", [])
        if not sources or not isinstance(sources, list):
            raise ValueError("Agrega una carpeta por episodio.")
        command = [sys.executable, "-m", "daw_podcast_automation", "audio-folder-batch",
                   "--output-root", payload.get("output") or str(DEFAULT_OUTPUT_ROOT),
                   "--profile", payload.get("profile") or "podcast-stereo"]
        for source in sources:
            command.extend(["--source", source])
        _render_flags(command, payload)
        return self._spawn_command(command, process_kind="audio-folder-batch")

    def get_initial_state(self) -> dict[str, object]:
        return {
            "profiles": ["podcast-stereo", "podcast-mono"],
            "default_profile": "podcast-stereo",
            "default_output_root": str(DEFAULT_OUTPUT_ROOT),
            "repo_root": str(REPO_ROOT),
            "python_path": sys.executable,
            "python_label": f"Python {sys.version_info.major}.{sys.version_info.minor}",
            "general_log_path": str(GENERAL_LOG_PATH),
            "error_log_path": str(ERROR_LOG_PATH),
            "plugin_setup_ready": False,
            "review_folders": sys.argv[2:] if sys.argv[1:2] in (["--review"], ["--check-review"]) else [],
            "session_id": sys.argv[2] if len(sys.argv) == 3 and sys.argv[1] in ("--session", "--check-session") else "",
        }

    def pick_logic_project(self) -> str | None:
        self._require_window()
        result = self.window.create_file_dialog(  # type: ignore[union-attr]
            webview.OPEN_DIALOG,
            allow_multiple=False,
            directory=str(Path.home()),
            file_types=("Logic Project (*.logicx)",),
        )
        if result:
            return str(result[0])

        result = self.window.create_file_dialog(  # type: ignore[union-attr]
            webview.FOLDER_DIALOG,
            allow_multiple=False,
            directory=str(Path.home()),
        )
        if result:
            return str(result[0])
        return None

    def midi_interval(self, song: str) -> dict:
        from .logic_midi import song_interval
        return song_interval(Path(song).expanduser().resolve())

    def create_midi_song(self, source: str, song: str, output: str, start: float,
                         end: float, offset: float) -> dict:
        from .logic_midi import create_midi_song

        def progress(message):
            line = "[stage:midi] " + message
            append_general_log(line)
            self._emit_event("onProcessLine", {"line": line, "process_kind": "midi"})

        if not all(s.strip() for s in (source, song, output)):
            raise ValueError("Elige la sesión, la canción y la carpeta de salida.")
        with self.lock:
            if self.process is not None:
                raise ValueError("Espera a que termine el proceso actual.")
            try:
                return create_midi_song(Path(source), Path(song), Path(output), start, end, offset, progress)
            except Exception as exc:
                append_error_log(f"[midi] {type(exc).__name__}: {exc}")
                raise

    def pick_output_folder(self) -> str | None:
        self._require_window()
        result = self.window.create_file_dialog(  # type: ignore[union-attr]
            webview.FOLDER_DIALOG,
            allow_multiple=False,
            directory=str(DEFAULT_OUTPUT_ROOT.parent),
        )
        if result:
            return str(result[0])
        return None

    def pick_audio_folder(self) -> str | None:
        self._require_window()
        result = self.window.create_file_dialog(  # type: ignore[union-attr]
            webview.FOLDER_DIALOG,
            allow_multiple=False,
            directory=str(Path.home()),
        )
        if result:
            return str(result[0])
        return None

    def pick_audio_track(self) -> str | None:
        self._require_window()
        result = self.window.create_file_dialog(  # type: ignore[union-attr]
            webview.OPEN_DIALOG,
            allow_multiple=False,
            directory=str(Path.home()),
            file_types=(
                "Audio Files (*.wav;*.aif;*.aiff;*.caf;*.mp3)",
            ),
        )
        if result:
            return str(result[0])
        return None

    def pick_json_file(self) -> str | None:
        self._require_window()
        result = self.window.create_file_dialog(  # type: ignore[union-attr]
            webview.OPEN_DIALOG,
            allow_multiple=False,
            directory=str(Path.home()),
            file_types=("JSON Files (*.json)",),
        )
        if result:
            return str(result[0])
        return None

    def pick_review_project(self, multiple: bool = False):
        self._require_window()
        result = self.window.create_file_dialog(  # type: ignore[union-attr]
            webview.FOLDER_DIALOG,
            allow_multiple=multiple,
            directory=str(DEFAULT_OUTPUT_ROOT),
        )
        if multiple:
            return [str(folder) for folder in result or ()]
        if result:
            return str(result[0])
        return None

    def request_permissions(self, payload: dict[str, object]) -> dict[str, object]:
        self._require_window()
        source = _first_present_path(
            str(payload.get("audio_source", "")).strip(),
            str(payload.get("logic_source", "")).strip(),
        )
        output_root = _path_or_default(str(payload.get("output_root", "")).strip(), DEFAULT_OUTPUT_ROOT)
        prompt_dir = _permission_prompt_dir(source)

        result = self.window.create_file_dialog(  # type: ignore[union-attr]
            webview.FOLDER_DIALOG,
            allow_multiple=False,
            directory=str(prompt_dir),
        )
        selected_path = Path(result[0]).expanduser().resolve() if result else source

        checks: list[dict[str, object]] = []
        if selected_path is not None:
            checks.append(_check_read_access(selected_path))
        checks.append(_check_write_access(output_root))

        ok = all(bool(item["ok"]) for item in checks)
        if not ok:
            _open_privacy_settings()

        return {
            "ok": ok,
            "selected_path": str(selected_path) if selected_path is not None else "",
            "output_root": str(output_root),
            "checks": checks,
            "opened_privacy_settings": not ok,
        }

    def run_session(self, payload: dict[str, object]) -> dict[str, object]:
        source = str(payload.get("source", "")).strip()
        output_root = str(payload.get("output_root", "")).strip() or str(DEFAULT_OUTPUT_ROOT)
        profile = str(payload.get("profile", "podcast-stereo")).strip() or "podcast-stereo"
        mode = str(payload.get("mode", "run")).strip()

        if not source:
            raise ValueError("Selecciona un proyecto de Logic antes de ejecutar.")
        if mode not in {"run", "prepare-mix"}:
            raise ValueError(f"Modo no soportado: {mode}")

        source_is_copy = False
        original_source = source
        if _is_cloud_storage_path(Path(source)):
            source = str(self._copy_cloud_logic_project_for_cli(Path(source), profile, Path(output_root)))
            source_is_copy = True

        command = [
            sys.executable,
            "-m",
            "daw_podcast_automation",
            mode,
            "--source",
            source,
            "--profile",
            profile,
            "--output-root",
            output_root,
        ]
        if source_is_copy:
            command.append("--source-is-copy")
        if mode == "run" and payload.get("project_bounce"):
            command.append("--project-bounce")
        if mode == "prepare-mix" and bool(payload.get("open_in_logic", False)):
            command.append("--open-in-logic")

        return self._spawn_command(command, process_kind=mode, original_source=original_source)

    def _copy_cloud_logic_project_for_cli(self, source: Path, profile_name: str, output_root: Path) -> Path:
        profile = get_profile(profile_name)
        plan = build_run_plan(source_project=source, profile=profile, output_root=output_root)
        self._emit_event(
            "onProcessLine",
            {
                "line": "[stage:prepare-mix] Copiando proyecto desde CloudStorage dentro de la app",
                "process_kind": "copy-project",
            },
        )
        working_copy = copy_logic_project(plan.source_project, plan.working_copy)
        self._emit_event(
            "onProcessLine",
            {
                "line": f"working_copy: {working_copy}",
                "process_kind": "copy-project",
            },
        )
        return working_copy

    def analyze_audio_track(self, payload: dict[str, object]) -> dict[str, object]:
        source = str(payload.get("source", "")).strip()
        report = str(payload.get("report", "")).strip()
        profile = str(payload.get("profile", "podcast-stereo")).strip() or "podcast-stereo"
        window_seconds = str(payload.get("window_seconds", "0.25")).strip()
        delta_db = str(payload.get("delta_db", "6.0")).strip()
        silence_top_db = str(payload.get("silence_top_db", "35.0")).strip()

        if not source:
            raise ValueError("Selecciona un archivo de audio para analizar.")
        if not report:
            report = str(DEFAULT_OUTPUT_ROOT / f"{Path(source).stem}__analysis.json")

        command = [
            sys.executable,
            "-m",
            "daw_podcast_automation",
            "analyze-track",
            "--input",
            source,
            "--report",
            report,
            "--profile",
            profile,
            "--window-seconds",
            window_seconds,
            "--delta-db",
            delta_db,
            "--silence-top-db",
            silence_top_db,
        ]
        return self._spawn_command(command, process_kind="analyze-track")

    def init_audio_folder_config(self, payload: dict[str, object]) -> dict[str, object]:
        source = str(payload.get("source", "")).strip()
        output = str(payload.get("output", "")).strip()
        project_name = str(payload.get("project_name", "")).strip()

        if not source:
            raise ValueError("Selecciona una carpeta de audios.")
        if not output:
            output = str(Path(payload.get("output_root") or DEFAULT_OUTPUT_ROOT) /
                         f"{Path(source).name}__audio-folder-config.json")

        command = [
            sys.executable,
            "-m",
            "daw_podcast_automation",
            "audio-folder-init",
            "--source",
            source,
            "--output",
            output,
        ]
        if project_name:
            command.extend(["--project-name", project_name])

        return self._spawn_command(command, process_kind="audio-folder-init")

    def build_audio_folder_project(self, payload: dict[str, object]) -> dict[str, object]:
        source = str(payload.get("source", "")).strip()
        config = str(payload.get("config", "")).strip()
        output_root = str(payload.get("output_root", "")).strip() or str(DEFAULT_OUTPUT_ROOT)
        project_name = str(payload.get("project_name", "")).strip()
        profile = str(payload.get("profile", "podcast-stereo")).strip() or "podcast-stereo"
        max_tracks = str(payload.get("max_tracks", "")).strip()

        if not source:
            raise ValueError("Selecciona una carpeta de audios.")

        command = [
            sys.executable,
            "-m",
            "daw_podcast_automation",
            "audio-folder-project",
            "--source",
            source,
            "--output-root",
            output_root,
            "--profile",
            profile,
        ]
        temporary_config = None
        if payload.get("tracks"):
            root = Path(output_root).expanduser().resolve()
            if root.is_relative_to(Path(source).expanduser().resolve()):
                raise ValueError("Elige una salida fuera de la carpeta de origen.")
            root.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(mode="w", prefix="audio-folder-config-", suffix=".json",
                                    dir=root, delete=False, encoding="utf-8") as handle:
                temporary_config = Path(handle.name)
                json.dump({"tracks": payload["tracks"], "source_folder": source,
                           "bus_trim_db": payload.get("bus_trim_db", "auto"),
                           "logic_selection": payload.get("logic"), "selection_confirmed": payload.get("confirmed") is True},
                          handle, allow_nan=False)
                config = handle.name
        if config:
            command.extend(["--config", config])
        if project_name:
            command.extend(["--project-name", project_name])
        if max_tracks:
            command.extend(["--max-tracks", max_tracks])

        try:
            return self._spawn_command(command, process_kind="audio-folder-project", temporary_config=temporary_config)
        except Exception:
            if temporary_config:
                temporary_config.unlink(missing_ok=True)
            raise

    def render_audio_folder_master(self, payload: dict[str, object]) -> dict[str, object]:
        project = str(payload.get("project", "")).strip()
        profile = str(payload.get("profile", "podcast-stereo")).strip() or "podcast-stereo"

        if not project:
            raise ValueError("Selecciona un review project antes de generar el master.")

        command = [
            sys.executable,
            "-m",
            "daw_podcast_automation",
            "audio-folder-render",
            "--project",
            project,
            "--profile",
            profile,
        ]
        _render_flags(command, payload)
        if payload.get("auto_claps"):
            command.append("--auto-claps")
        if payload.get("instrument"):
            command.extend(["--instrument", str(payload["instrument"]),
                            "--instrument-start", str(payload.get("instrument_start", 0)),
                            "--instrument-gain", str(payload.get("instrument_gain", 0))])
        cuts = payload.get("cuts")
        if not cuts:
            return self._spawn_command(command, process_kind="audio-folder-render")
        encoded = json.dumps(cuts, allow_nan=False)
        with NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as handle:
            temporary = Path(handle.name)
            handle.write(encoded)
        try:
            command.extend(["--cuts", str(temporary)])
            return self._spawn_command(command, process_kind="audio-folder-render", temporary_config=temporary)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise

    def open_path(self, path: str) -> None:
        if not path:
            return
        target = Path(path).expanduser().resolve()
        if target == DEFAULT_OUTPUT_ROOT:
            target.mkdir(parents=True, exist_ok=True)
        if not target.is_dir():
            raise ValueError("No se encontro la carpeta de salida.")
        subprocess.run(["open", str(target)], check=False)

    def cancel_process(self) -> bool:
        with self.lock:
            proc = self.process
            if not self.cancellable or self.cancelled or not proc or proc.poll() is not None:
                return False
            try:
                os.killpg(proc.pid, signal.SIGINT)
            except ProcessLookupError:
                return False
            self.cancelled = True
            return True

    def _spawn_command(self, command: list[str], *, process_kind: str,
                       temporary_config: Path | None = None, original_source: str = "") -> dict[str, object]:
        self._require_window()
        with self.lock:
            if self.process is not None:
                append_error_log(f"[gui] Intento de lanzar `{process_kind}` con otro proceso en marcha.")
                raise ValueError("Ya hay un proceso en marcha. Espera a que termine antes de lanzar otro.")

            env = os.environ.copy()
            if "--source-is-copy" in command:
                env["LPA_WORKING_COPY"] = command[command.index("--source") + 1]
                env["LPA_ORIGINAL_PROJECT"] = original_source
            if getattr(sys, "frozen", False):
                command = [sys.executable, "--cli", *command[3:]]
                env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
            env["PYTHONUNBUFFERED"] = "1"
            env["PYTHONPATH"] = str(REPO_ROOT / "src")
            env["PATH"] = _subprocess_path(env.get("PATH", ""))
            self.session_log_path = create_session_log_path(process_kind)
            append_general_log(
                f"[gui] Lanzando `{process_kind}` | session_log={self.session_log_path} | command={' '.join(command)}"
            )
            self.process = subprocess.Popen(
                command,
                start_new_session=True,
                cwd=Path.home() if getattr(sys, "frozen", False) else REPO_ROOT,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            self.cancelled = False
            self.cancellable = process_kind in {"audio-folder-project", "audio-folder-render",
                                               "analyze-track", "audio-folder-batch"}

        threading.Thread(
            target=self._stream_process_output,
            args=(self.process, process_kind, temporary_config),
            daemon=True,
        ).start()
        return {"started": True}

    def _stream_process_output(
        self,
        process: subprocess.Popen[str],
        process_kind: str,
        temporary_config: Path | None,
    ) -> None:
        self._emit_event(
            "onProcessState",
            {
                "status": "running",
                "cancellable": self.cancellable,
                "process_kind": process_kind,
                "message": "Proceso en marcha.",
                "session_log_path": str(self.session_log_path) if self.session_log_path is not None else "",
            },
        )

        assert process.stdout is not None
        for raw_line in process.stdout:
            line = raw_line.rstrip("\n")
            if line.startswith("[stage:delivery]"):
                with self.lock:
                    self.cancellable = False
            if line.startswith("[stage:batch]"):
                with self.lock:
                    self.cancellable = True
            self._append_session_line(process_kind, line)
            self._emit_event(
                "onProcessLine",
                {
                    "line": line,
                    "process_kind": process_kind,
                },
            )

        return_code = process.wait()
        if temporary_config:
            try:
                temporary_config.unlink(missing_ok=True)
            except OSError as exc:
                append_error_log(f"[gui] No se pudo retirar la configuracion temporal: {exc}")
        with self.lock:
            cancelled = self.cancelled and return_code != 0
            self.cancellable = False
            self.process = None
            session_log_path = self.session_log_path
            self.session_log_path = None

        append_general_log(
            f"[gui] `{process_kind}` termino con return_code={return_code} | session_log={session_log_path}"
        )
        if cancelled:
            if session_log_path:
                append_path_log(session_log_path, "Proceso cancelado por el usuario.")
        elif return_code != 0:
            append_error_log(
                f"[gui] `{process_kind}` termino con error. return_code={return_code} | session_log={session_log_path}"
            )

        self._emit_event(
            "onProcessState",
            {
                "status": "cancelled" if cancelled else "success" if return_code == 0 else "error",
                "process_kind": process_kind,
                "return_code": return_code,
                "message": "Proceso terminado." if return_code == 0 else "Proceso terminado con error.",
                "session_log_path": str(session_log_path) if session_log_path is not None else "",
            },
        )

    def _emit_event(self, event_name: str, payload: dict[str, object]) -> None:
        if self.window is None:
            return
        script = f"window.{event_name}({json.dumps(payload, ensure_ascii=True)});"
        self.window.evaluate_js(script)

    def _require_window(self) -> None:
        if self.window is None:
            raise RuntimeError("La ventana de la app no esta inicializada.")

    def _append_session_line(self, process_kind: str, line: str) -> None:
        if self.session_log_path is not None:
            with self.session_log_path.open("a", encoding="utf-8") as handle:
                handle.write(f"{line}\n")
        append_general_log(f"[{process_kind}] {line}")
        if line.startswith("error:") or "Traceback" in line:
            append_error_log(f"[{process_kind}] {line}")


def _render_flags(command, payload):
    if payload.get("video"):
        command.append("--video")
    command.extend(["--intensity", str(payload.get("intensity", "balanced"))])
    if payload.get("shorten"):
        command.append("--shorten-silence")
    if payload.get("project_bounce"):
        command.append("--project-bounce")
    if payload.get("stems"):
        command.append("--stems")
    if payload.get("process") is False:
        command.append("--no-processing")


def main() -> int:
    append_general_log("[gui] Abriendo Logic Podcast Automation.")
    checking = sys.argv[1:2] in (["--check-review"], ["--check-session"], ["--check-save"])
    bridge = AppBridge()
    window = webview.create_window(
        "Logic Podcast Automation",
        url=(ASSETS_ROOT / "index.html").as_uri(),
        width=1380,
        height=920,
        min_size=(720, 560),
        hidden=checking,
        js_api=bridge,
        background_color="#f5f5f7",
    )
    bridge.window = window

    def stop_player():
        bridge.playback({"action": "pause"})

    window.events.closed += stop_player
    if checking:
        from .review_check import check_save, check_window
        success = threading.Event()
        if sys.argv[1] == "--check-save":
            with TemporaryDirectory() as tmp:
                bridge._sessions = SessionLibrary(Path(tmp))
                webview.start(check_save, (window, bridge, success))
        else:
            webview.start(check_window, (window, success))
        return 0 if success.is_set() else 1
    webview.start(debug=False)
    return 0


def _first_present_path(*values: str) -> Path | None:
    for value in values:
        if value:
            return Path(value).expanduser().resolve()
    return None


def _path_or_default(value: str, default: Path) -> Path:
    return Path(value).expanduser().resolve() if value else default


def _is_cloud_storage_path(path: Path) -> bool:
    return "CloudStorage" in path.expanduser().parts


def _permission_prompt_dir(source: Path | None) -> Path:
    if source is None:
        return Path.home()
    if source.exists() and source.is_dir():
        return source
    if source.parent.exists():
        return source.parent
    return Path.home()


def _check_read_access(path: Path) -> dict[str, object]:
    try:
        if path.is_dir():
            probe_file = _first_file_for_permission_probe(path)
            if probe_file is not None:
                with probe_file.open("rb") as handle:
                    handle.read(1)
            else:
                next(path.iterdir(), None)
        else:
            with path.open("rb") as handle:
                handle.read(1)
        return {"kind": "read", "path": str(path), "ok": True, "message": "Lectura OK."}
    except Exception as exc:
        return {
            "kind": "read",
            "path": str(path),
            "ok": False,
            "message": f"No se pudo leer esta ruta: {exc}",
        }


def _first_file_for_permission_probe(path: Path) -> Path | None:
    visited_dirs = 0
    for root, _dirnames, filenames in os.walk(path):
        visited_dirs += 1
        if filenames:
            return Path(root) / filenames[0]
        if visited_dirs >= 80:
            return None
    return None


def _check_write_access(path: Path) -> dict[str, object]:
    try:
        path.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(prefix=".lpa-permission-", dir=path, delete=True) as handle:
            handle.write(b"ok")
            handle.flush()
        return {"kind": "write", "path": str(path), "ok": True, "message": "Escritura OK."}
    except Exception as exc:
        return {
            "kind": "write",
            "path": str(path),
            "ok": False,
            "message": f"No se pudo escribir en esta ruta: {exc}",
        }


def _open_privacy_settings() -> None:
    subprocess.run(
        ["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"],
        check=False,
    )


def _subprocess_path(current_path: str) -> str:
    preferred = ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/opt/homebrew/sbin", "/usr/local/sbin"]
    existing = [item for item in current_path.split(":") if item]
    merged = []
    for item in preferred + existing:
        if item not in merged:
            merged.append(item)
    return ":".join(merged)


if __name__ == "__main__":
    raise SystemExit(main())
