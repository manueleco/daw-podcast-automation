"""Drive the native Logic MIDI dialogs only on owned project copies."""
from __future__ import annotations

import json
import math
import plistlib
import shutil
import subprocess
import time
import unicodedata
from pathlib import Path
from uuid import uuid4

from .fs import copy_logic_project
from .logic import LogicAutomationError
from .logic_tracks import _document
from .midi_clip import extract_clip
from .workflow import get_logic_project_container, resolve_logic_project_path


def _require(condition, message):
    if not condition:
        raise LogicAutomationError(message)


def _wait(fn, message, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = fn()
        if result:
            return result
        time.sleep(.15)
    raise LogicAutomationError(message)


def _text(value):
    return unicodedata.normalize("NFC", str(value or ""))


class LogicMidi:
    def __init__(self):
        import ApplicationServices as ax
        import Quartz
        from AppKit import NSRunningApplication

        self.ax, self.q = ax, Quartz
        _require(ax.AXIsProcessTrusted(), "Activa Accesibilidad para la app y vuelve a abrirla.")
        self.apps = lambda: NSRunningApplication.runningApplicationsWithBundleIdentifier_("com.apple.logic10")
        self.app = None
        if self.apps():
            self.attach()
            _require(not self.documents(), "Cierra los proyectos abiertos de Logic antes de crear la copia MIDI.")

    def attach(self):
        apps = self.apps()
        _require(len(apps) == 1, "Se necesita una sola instancia de Logic.")
        self.app = self.ax.AXUIElementCreateApplication(apps[0].processIdentifier())
        self.ax.AXUIElementSetMessagingTimeout(self.app, 1)

    def get(self, item, key):
        if item is not None:
            error, val = self.ax.AXUIElementCopyAttributeValue(item, "AX" + key, None)
            if not error:
                return val
        return None

    def children(self, item):
        return self.get(item, "Children") or []

    def walk(self, node, depth=6):
        yield node
        if depth:
            for child in self.children(node)[:100]:
                yield from self.walk(child, depth-1)

    def find(self, node, label, key="Description", depth=6):
        return next((e for e in self.walk(node, depth) if self.get(e, key) == label), None)

    def documents(self):
        return [_text(p) for w in self.get(self.app, "Windows") or []
                if (p := _document(self.get(w, "Document")))]

    def focused(self):
        return self.get(self.app, "FocusedWindow")

    def owns_focus(self):
        return self.get(self.app, "Frontmost") and self.documents() == [_text(self.path)]

    def window(self):
        win = self.focused()
        _require(self.owns_focus() and _text(_document(self.get(win, "Document"))) == _text(self.path),
                 "Cambió la ventana de Logic. Revisa la copia antes de continuar.")
        bar = next((e for e in self.children(win) if self.get(e, "Role") == "AXToolbar"), None)
        for control in ("Play", "Record"):
            _require(self.get(self.find(bar, control), "Value") == 0,
                     "Detén la reproducción y la grabación. Mantén visibles los controles de transporte.")
        return win

    def press(self, button):
        _require(self.owns_focus() and button is not None and self.get(button, "Enabled")
                 and not self.ax.AXUIElementPerformAction(button, "AXPress"),
                 "No se pudo accionar el control esperado en Logic.")

    def open(self, path):
        _require(not self.app or not self.documents(), "Cierra las otras sesiones antes de continuar.")
        self.path = path
        subprocess.run(["open", "-a", "Logic Pro", str(path)], check=True, timeout=20)
        _wait(self.apps, "No se inició Logic.", 30)
        self.attach()
        self.ax.AXUIElementSetAttributeValue(self.app, "AXFrontmost", True)
        deadline = time.monotonic() + 75
        while time.monotonic() < deadline:
            window = self.focused()
            if _text(_document(self.get(window, "Document"))) == _text(path):
                self.ax.AXUIElementSetAttributeValue(self.app, "AXFrontmost", True)
                time.sleep(1)
                self.window()
                return
            if self.get(window, "Description") == "Alert Collector":
                cells = [self.get(o, "Description") for o in self.walk(window)
                         if self.get(o, "Role") == "AXCell"]
                if cells and all("MIDI interfaces" in str(c) for c in cells):
                    button = self.find(window, "Continue", "Title", 1)
                    self.ax.AXUIElementSetAttributeValue(self.app, "AXFrontmost", True)
                    time.sleep(.4)
                    _require(self.get(self.app, "Frontmost") and not self.documents() and button
                             and not self.ax.AXUIElementPerformAction(button, "AXPress"),
                             "Comprueba los puertos MIDI desconectados de la copia.")
                    time.sleep(.8)
            time.sleep(.35)
        raise LogicAutomationError("No se pudo abrir la copia. Revisa avisos, audio o permisos de Logic.")

    def menu(self, *items):
        self.window()
        node = self.get(self.app, "MenuBar")
        for title in ("File", *items):
            entry = self.find(node, title, "Title", 1)
            _require(entry is not None, f"No se encontró {title}. Este flujo requiere Logic en inglés.")
            if title != items[-1]:
                node = next(iter(self.children(entry)), None)
        self.press(entry)

    def close_copy(self, discard=False):
        self.menu("Close Project")
        time.sleep(.6)
        if discard and self.documents():
            alert = self.focused()
            expected = f"Do you want to save the changes made to the document “{self.path.name}”?"
            if any(_text(self.get(o, "Value")) == _text(expected) for o in self.children(alert)):
                self.press(self.find(alert, "Don’t Save", "Title", 1))
        _wait(lambda: not self.documents(), "Comprueba el diálogo de cierre de la copia en Logic.")

    def tracks(self):
        area = self.find(self.window(), "Tracks", depth=1)
        content = self.find(area, "Tracks contents")
        headers = self.find(area, "Tracks header")
        _require(headers and content, "Muestra la ventana Tracks de la copia de Logic.")
        rows = list(self.children(headers))
        lanes = list(self.children(content))
        _require(rows and len(lanes) >= len(rows), "No se pudieron leer las pistas de Logic.")
        return [(row, list(self.children(lane))) for row, lane in zip(rows, lanes)]

    def mute(self, index, enabled):
        row = self.tracks()[index][0]
        control = self.find(row, "Mute", depth=1)
        if self.get(control, "Value") == int(enabled):
            return
        _require(self.get(control, "Value") == int(not enabled), "No se pudo comprobar el mute.")
        ax, q = self.ax, self.q
        pos = ax.AXValueGetValue(self.get(control, "Position"), ax.kAXValueCGPointType, None)[1]
        size = ax.AXValueGetValue(self.get(control, "Size"), ax.kAXValueCGSizeType, None)[1]
        point = (pos.x + size.width / 2, pos.y + size.height / 2)
        hit = ax.AXUIElementCopyElementAtPosition(self.app, *point, None)[1]
        _require(hit == control and self.owns_focus(), "El mute está tapado. Amplía la ventana Tracks.")
        for kind in (q.kCGEventLeftMouseDown, q.kCGEventLeftMouseUp):
            q.CGEventPost(q.kCGHIDEventTap, q.CGEventCreateMouseEvent(None, kind, point, 0))
            time.sleep(.1)
        _wait(lambda: self.get(self.find(self.tracks()[index][0], "Mute", depth=1), "Value") == int(enabled),
              "Logic no confirmó el mute.", 3)

    def _key(self, window, code, flags=0):
        _require(self.owns_focus() and self.focused() == window, "Logic perdió el foco al elegir el archivo.")
        q = self.q
        for down in (True, False):
            event = q.CGEventCreateKeyboardEvent(None, code, down)
            q.CGEventSetFlags(event, flags)
            q.CGEventPost(q.kCGHIDEventTap, event)

    def file_dialog(self, path, *, saving):
        title, action = ("Save MIDI File as:", "Save") if saving else ("Import", "Import")
        _wait(lambda: self.get(self.focused(), "Title") == title, "No apareció el selector MIDI de Logic.")
        ax = self.ax
        time.sleep(1)
        if saving:
            name = next((e for e in self.walk(self.focused(), 2) if self.get(e, "Role") == "AXTextField"
                         and self.get(e, "Value") is not None), None)
            _require(name and not path.exists() and not ax.AXUIElementSetAttributeValue(name, "AXValue", path.name),
                     "No se pudo preparar el nombre del archivo MIDI.")
        panel = self.focused()
        _require(self.get(panel, "Title") == title, "Cambió el diálogo MIDI.")
        self._key(panel, 5, self.q.kCGEventFlagMaskCommand | self.q.kCGEventFlagMaskShift)
        self.choose_path(path, saving, title, action)

    def choose_path(self, path, saving, title, action):
        ax = self.ax
        _wait(lambda: self.get(self.focused(), "Role") == "AXSheet", "No se pudo abrir Ir a la carpeta.")
        field = self.find(self.focused(), "AXTextField", "Role", 1)
        time.sleep(.4)
        value = str(path.parent) + "/" if saving else str(path)
        _require(field and not ax.AXUIElementSetAttributeValue(field, "AXValue", value),
                 "No se pudo seleccionar la ruta del MIDI.")
        time.sleep(.65)
        _require(_text(self.get(field, "Value")).rstrip("/") == _text(value).rstrip("/"),
                 "Cambió la ruta MIDI.")
        sheet = self.focused()
        _require(self.get(sheet, "Role") == "AXSheet" and self.find(sheet, "AXTextField", "Role", 1) == field,
                 "Cambió el destino durante la selección MIDI.")
        self._key(sheet, 36)
        _wait(lambda: self.get(self.focused(), "Title") == title, "No se encontró la carpeta MIDI.")
        time.sleep(.55)
        panel = self.focused()
        _require(any(_text(self.get(e, "Value")) == _text(path.parent.name) for e in self.walk(panel, 2)
                     if self.get(e, "Role") == "AXPopUpButton"), "No coincide el destino MIDI.")
        if saving:
            name = next((e for e in self.walk(panel, 2) if self.get(e, "Role") == "AXTextField"
                         and str(self.get(e, "Value")).endswith(".mid")), None)
            _require(name and not path.exists() and not ax.AXUIElementSetAttributeValue(name, "AXValue", path.name)
                     and self.get(name, "Value") == path.name, "No se pudo confirmar el nombre del archivo MIDI.")
        else:
            selected = [o for o in self.walk(panel, 9) if self.get(o, "Role") == "AXRow" and self.get(o, "Selected")]
            _require(len(selected) == 1 and self.find(selected[0], path.name, "Value", 3),
                     "No se pudo confirmar la selección del MIDI.")
        button = next((o for o in self.walk(panel, 2)
                       if self.get(o, "Role") == "AXButton" and self.get(o, "Title") == action), None)
        self.press(button)
        time.sleep(1)

    def export(self, path):
        def regions():
            return [(i, o) for i, (_, lane) in enumerate(self.tracks()) for o in lane
                    if self.get(o, "RoleDescription") == "Region"]

        def midi(el):
            return "MIDI region." in str(self.get(el, "Help"))

        tracks = {i for i, o in regions() if midi(o)}
        _require(tracks, "No se encontraron regiones MIDI visibles. Expande las pilas en una copia.")
        for index in sorted(tracks):
            self.mute(index, False)
        for _, el in regions():
            if bool(self.get(el, "Selected")) != midi(el):
                _require(not self.ax.AXUIElementSetAttributeValue(el, "AXSelected", midi(el)),
                         "Logic no permitió seleccionar las regiones MIDI.")
        selection = regions()
        _require(selection and all(bool(self.get(o, "Selected")) == midi(o) for _, o in selection),
                 "No coincide la selección MIDI.")
        self.menu("Export", "Selection as MIDI File…")
        self.file_dialog(path, saving=True)
        _wait(lambda: path.is_file() and path.stat().st_size > 60,
              "La exportación MIDI está vacía. Revisa los muteos de región y las tomas.")

    def audio_state(self):
        return [(_text(self.get(row, "Description")), self.get(self.find(row, "Mute", depth=1), "Value"),
                 self.get(self.find(row, "Solo", depth=1), "Value")) for row, _ in self.tracks()]

    def verify(self, before, labels, muted=True):
        rows = self.tracks()
        state = self.audio_state()
        _require(len(rows) == len(state) == len(before) + len(labels) and state[:len(before)] == before,
                 "Cambió la distribución o el mute de una pista previa. No se confirmó la copia.")
        found = []
        for index in range(len(before), len(rows)):
            _, lane = rows[index]
            _require(len(lane) == 1 and "MIDI region." in str(self.get(lane[0], "Help"))
                     and "starts at 1 bar  and ends" in str(self.get(lane[0], "Help")),
                     "El MIDI no comienza en el primer compás de la canción.")
            found.append(_text(self.get(lane[0], "Description")).removesuffix(", muted"))
            if muted:
                _require(state[index][1:] == (1, 0), "No se confirmó el mute de las pistas MIDI.")
        _require(sorted(found) == sorted(map(_text, labels)), "Logic no conservó los nombres de las regiones MIDI.")

    def insert(self, path, labels, bpm):
        bar = self.find(self.window(), "AXToolbar", "Role", 1)
        _require(self.get(self.find(bar, "Tempo"), "Value") == bpm, "El tempo de destino no coincide.")
        beginning = next((o for o in self.children(bar)
                          if str(self.get(o, "Description")).startswith("Go to Beginning")), None)
        if beginning:
            self.press(beginning)
            time.sleep(.5)
        _require(all(self.get(self.find(bar, unit), "Value") == 1 for unit in ("bar", "beat")),
                 "Muestra Beats & Project y sitúa el cabezal en el compás 1.")
        before = self.audio_state()
        _require(all(mute in (0, 1) and solo in (0, 1) for _, mute, solo in before),
                 "Muestra los controles Mute y Solo para verificar las pistas de audio.")
        _require(not any("MIDI region." in str(self.get(o, "Help")) for _, lane in self.tracks() for o in lane),
                 "La canción ya tiene MIDI. Usa el proyecto de audio para evitar duplicados.")
        self.menu("Import", "MIDI File…")
        self.file_dialog(path, saving=False)
        self.finish_import(before, labels)

    def finish_import(self, before, labels):
        panel = self.focused()
        if self.find(panel, "Also import tempo information?", "Value", 1):
            self.press(self.find(panel, "No", "Title", 1))
        _wait(lambda: _text(_document(self.get(self.focused(), "Document"))) == _text(self.path),
              "Revisa las opciones de importación en Logic.", 25)
        time.sleep(1)
        editors = self.find(self.window(), "Editors", depth=3)
        if self.get(editors, "Value"):
            self.press(editors)
            time.sleep(.7)
        self.verify(before, labels, muted=False)
        for index in range(len(before), len(before)+len(labels)):
            self.mute(index, True)
        self.verify(before, labels)
        self.menu("Save")
        time.sleep(1.5)
        self.close_copy()
        self.open(self.path)
        self.verify(before, labels)


def _copy(project, folder):
    source = get_logic_project_container(project)
    copy_logic_project(project, folder)
    return folder if source == project else folder / project.name


def _tempo(project):
    info = plistlib.loads((project / "Resources/ProjectInformation.plist").read_bytes())
    variant = int(info.get("ActiveVariant", 0))
    metadata = project / "Alternatives" / f"{variant:03d}" / "MetaData.plist"
    return float(plistlib.loads(metadata.read_bytes())["BeatsPerMinute"])


def song_interval(song):
    for parent in (song.parent, song.parent.parent):
        report = parent / "export.json"
        if report.is_file() and report.stat().st_size < 1_000_000:
            data = json.loads(report.read_text(encoding="utf-8"))
            if "frames" in data and "rate" in data and "start" in data and "end" in data:
                return {"start": data["start"], "end": data["end"]}
    return {}


def create_midi_song(source, song, output, start, end, offset=0., progress=print):
    source, song = map(resolve_logic_project_path, (source, song))
    output = output.expanduser().resolve()
    _require(source.is_dir() and song.is_dir() and not source.samefile(song),
             "Elige dos proyectos .logicx distintos.")
    _require(all(math.isfinite(x) for x in (start, end, offset)) and start >= 0
             and start + offset >= 0 and 3 <= end-start <= 900, "Revisa los tiempos en segundos y el desfase.")
    _require(not any(p.suffix.lower() == ".logicx" for p in (output, *output.parents))
             and not any(output.is_relative_to(get_logic_project_container(p)) for p in (source, song)),
             "Elige una salida fuera de ambos proyectos.")
    bpm = _tempo(song)
    logic = LogicMidi()
    target = output / f"{song.stem} MIDI"
    if target.exists() or target.is_symlink():
        target = output / f"{song.stem} MIDI {uuid4().hex[:8]}"
    target.mkdir(parents=True)
    temporary = target / "Consulta" / source.name
    raw = target / "Fuente.mid"
    midi = target / "Notas.mid"
    progress("Copiando la sesión para consultar el MIDI")
    temporary.parent.mkdir()
    staged = _copy(source, temporary if get_logic_project_container(source) == source else temporary.parent / "Proyecto")
    progress("Exportando regiones MIDI de la copia")
    logic.open(staged)
    logic.export(raw)
    logic.close_copy(discard=True)
    shutil.rmtree(temporary.parent)
    progress("Recortando notas y pedal")
    report = extract_clip(raw, midi, start, end, bpm=bpm, offset=offset)
    raw.unlink()
    progress("Importando en un proyecto nuevo de Logic")
    is_package = get_logic_project_container(song) == song
    result = _copy(song, target / (target.name + ".logicx" if is_package else "Proyecto"))
    if not is_package:
        result = result.rename(result.with_name(target.name + ".logicx"))
    logic.open(result)
    logic.insert(midi, [t["name"] for t in report["tracks"]], bpm)
    report.update(project=result.relative_to(target).as_posix(), muted=True)
    (target / "midi.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    progress("Proyecto reabierto y mutes verificados")
    return dict(folder=str(target), project=str(result), count=len(report["tracks"]),
                notes=sum(t["notes"] for t in report["tracks"]))
