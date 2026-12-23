"""Read the controls exposed by Logic's track headers. Never infer file inclusion."""
from __future__ import annotations

import re
from collections import deque
from pathlib import Path
from time import monotonic
from urllib.parse import unquote, urlsplit

TRACK = re.compile(r"\b(track|pista|track header|cabecera de pista)\b", re.I)
SKIP = re.compile(r"\b(mixer|mezclador|inspector|channel strip|canal|region|región|plug-in)\b", re.I)
BUTTONS = {"m": "mute", "mute": "mute", "mute track": "mute", "silenciar": "mute",
           "silenciar pista": "mute", "silencio": "mute", "s": "solo", "solo": "solo",
           "solo track": "solo", "solo de pista": "solo"}
GROUPS = {"AXGroup", "AXRow", "AXCell", "AXLayoutItem"}


def _state(value):
    if str(value).strip().lower() in {"1", "true", "on"}:
        return True
    if str(value).strip().lower() in {"0", "false", "off"}:
        return False
    return None


def read_headers(window, get, *, limit=1800, seconds=8):
    deadline = monotonic() + seconds
    pending = deque([(window, None, 0)])
    rows = []
    visited = 0
    partial = False
    while pending and visited < limit and monotonic() < deadline:
        node, row, depth = pending.popleft()
        visited += 1
        role = get(node, "Role")
        if role in {"AXMenu", "AXMenuBar", "AXToolbar", "AXSheet", "AXPopover", "AXSlider",
                    "AXImage", "AXScrollBar", "AXValueIndicator", "AXLevelIndicator"}:
            continue
        description = str(get(node, "Description") or "").strip()
        title = str(get(node, "Title") or "").strip()
        if role == "AXDisclosureTriangle" and row is not None and not _state(get(node, "Value")):
            partial = True
        if role in {"AXCheckBox", "AXButton", "AXSwitch", "AXRadioButton"}:
            if row is not None:
                key = BUTTONS.get(description.casefold()) or BUTTONS.get(title.casefold())
                if key:
                    row[key] = None if key in row else _state(get(node, "Value"))
            continue
        if role in {"AXStaticText", "AXTextField"}:
            if row is not None:
                text = str(get(node, "Value") or title).strip()
                if text and not text.isnumeric() and len(text) <= 120:
                    row.setdefault("text", text)
            continue
        if role in GROUPS:
            if SKIP.search(description):
                continue
            if TRACK.search(description) or role == "AXRow" and row is None:
                row = {"name": title, "description": description}
                rows.append(row)
        if depth >= 22:
            partial = True
            continue
        children = get(node, "VisibleChildren") if role in {"AXOutline", "AXTable", "AXList"} else None
        children = children or get(node, "Children") or []
        if len(children) > 256:
            partial = True
        pending.extend((child, row, depth + 1) for child in children[:256])

    tracks = []
    for row in rows:
        if "mute" not in row and "solo" not in row:
            continue
        if not TRACK.search(row["description"]) and not {"mute", "solo"}.issubset(row):
            continue
        name = row["name"] or row.get("text") or row["description"] or "Sin nombre"
        tracks.append({"name": name, "mute": row.get("mute"), "solo": row.get("solo")})
    return tracks, partial or bool(pending)


def _document(document):
    url = urlsplit(str(document or ""))
    if url.scheme not in ("", "file") or not url.path.startswith("/"):
        return None
    path = Path(unquote(url.path))
    return next((p.resolve() for p in (path, *path.parents) if p.suffix.lower() == ".logicx"), None)


def project_window(app, get, project=None):
    """A floating mixer or plug-in can own focus instead of the Tracks window."""
    primary = get(app, "MainWindow") or get(app, "FocusedWindow")
    windows = list(get(app, "Windows") or [])
    if not windows:
        windows = [w for w in get(app, "Children") or [] if get(w, "Role") == "AXWindow"]
    if primary and primary not in windows:
        windows.insert(0, primary)
    if not windows:
        raise ValueError("Logic está abierto pero no expone ventanas. Muestra la ventana Pistas de la sesión y vuelve a leer.")
    if project:
        matches = [w for w in windows if _document(get(w, "Document")) == project.resolve()]
        if matches:
            windows = matches
    arrange = [w for w in windows if re.search(r"\b(tracks|pistas)\b", str(get(w, "Title") or ""), re.I)]
    candidates = arrange or windows
    if primary and primary in candidates:
        return primary
    if len(candidates) == 1:
        return candidates[0]
    raise ValueError("Hay varias ventanas de Logic. Selecciona la ventana Pistas del proyecto y vuelve a leer.")


def inspect_window(window, get, project=None):
    if not window:
        raise ValueError("Abre el proyecto en Logic y deja visibles las cabeceras de pista.")
    title = str(get(window, "Title") or "")
    original = get(window, "Document")
    document = _document(original)
    if project and document and project.resolve() != document:
        raise ValueError("La ventana de Logic no corresponde al proyecto elegido. Selecciona la ventana correcta y vuelve a leer.")
    tracks, partial = read_headers(window, get)
    if original != get(window, "Document") or title != str(get(window, "Title") or ""):
        raise ValueError("La ventana cambió durante la lectura. Vuelve a consultar las pistas.")
    return {"window": title or "Logic Pro", "matched": bool(document and project),
            "tracks": tracks, "partial": partial}


def live_tracks(source: str = "") -> dict:
    try:
        from AppKit import NSRunningApplication
        import ApplicationServices as ax
    except ImportError as exc:
        raise ValueError("La consulta de muteos requiere macOS y ApplicationServices.") from exc

    apps = NSRunningApplication.runningApplicationsWithBundleIdentifier_("com.apple.logic10")
    if len(apps) != 1:
        raise ValueError("Abre una sesión de Logic Pro con el proyecto que quieras consultar.")
    if not ax.AXIsProcessTrusted():
        raise ValueError("En Ajustes del Sistema > Privacidad y seguridad > Accesibilidad, autoriza esta app y vuelve a abrirla.")
    app = ax.AXUIElementCreateApplication(apps[0].processIdentifier())
    ax.AXUIElementSetMessagingTimeout(app, 0.4)

    def get(node, key):
        error, value = ax.AXUIElementCopyAttributeValue(node, "AX" + key, None)
        if error == ax.kAXErrorCannotComplete:
            raise ValueError("Logic no responde. Cierra los diálogos abiertos e inténtalo de nuevo.")
        return value if not error else None

    project = None
    if source.strip():
        root = Path(source.strip()).expanduser().resolve()
        if root.name.lower() == "audio files":
            root = root.parent
        if root.suffix.lower() == ".logicx":
            project = root
        else:
            packages = list(root.glob("*.logicx"))
            if len(packages) != 1:
                raise ValueError("Selecciona un único proyecto .logicx.")
            project = packages[0]
    window = project_window(app, get, project)
    result = inspect_window(window, get, project)
    if window != project_window(app, get, project):
        raise ValueError("Cambió la ventana de Logic. Vuelve a consultar las pistas.")
    return result
