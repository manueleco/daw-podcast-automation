from __future__ import annotations

import errno
import os
import shutil
from pathlib import Path

from .workflow import get_logic_project_container, resolve_logic_project_path


class LogicProjectCopyError(RuntimeError):
    pass


def copy_logic_project(source: Path, destination: Path) -> Path:
    source = get_logic_project_container(resolve_logic_project_path(source))
    destination = destination.expanduser().resolve()

    if not source.exists():
        raise FileNotFoundError(f"No existe el proyecto fuente: {source}")
    if source == destination:
        raise ValueError("La copia de trabajo no puede usar la misma ruta que el proyecto original.")
    if _is_inside(destination, source):
        raise ValueError("La copia de trabajo no puede crearse dentro del proyecto original.")
    if destination.exists():
        raise FileExistsError(f"La copia de trabajo ya existe: {destination}")

    destination.parent.mkdir(parents=True, exist_ok=True)

    owned = False
    try:
        if source.is_dir():
            destination.mkdir()
            owned = True
            _copy_directory_without_metadata(source, destination)
        else:
            with destination.open("xb") as out, source.open("rb") as original:
                owned = True
                shutil.copyfileobj(original, out)
    except PermissionError as exc:
        if owned:
            _cleanup_partial_copy(destination)
        raise LogicProjectCopyError(_copy_permission_message(source, destination)) from exc
    except OSError as exc:
        if owned:
            _cleanup_partial_copy(destination)
        if exc.errno in {errno.EPERM, errno.EACCES}:
            raise LogicProjectCopyError(_copy_permission_message(source, destination)) from exc
        raise

    return destination


def _copy_directory_without_metadata(source: Path, destination: Path) -> None:
    with os.scandir(source) as entries:
        for entry in entries:
            if entry.name.casefold() == "bounce-auto":
                continue
            source_path = Path(entry.path)
            destination_path = destination / entry.name
            if entry.is_symlink():
                if not source_path.is_file():
                    raise OSError(f"Consolida los recursos enlazados del proyecto: {source_path.name}")
                shutil.copyfile(source_path, destination_path)
            elif entry.is_dir(follow_symlinks=False):
                destination_path.mkdir()
                _copy_directory_without_metadata(source_path, destination_path)
            elif entry.is_file(follow_symlinks=False):
                shutil.copyfile(source_path, destination_path)


def _cleanup_partial_copy(destination: Path) -> None:
    if not destination.exists():
        return
    if destination.is_dir():
        shutil.rmtree(destination, ignore_errors=True)
    else:
        try:
            destination.unlink()
        except OSError:
            pass


def _is_inside(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _copy_permission_message(source: Path, destination: Path) -> str:
    message = [
        "macOS no permitio leer el proyecto original para crear la copia de trabajo.",
        f"source: {source}",
        f"destination: {destination}",
    ]
    if _is_cloud_storage_path(source):
        message.extend(
            [
                "El proyecto esta dentro de CloudStorage. En Google Drive/iCloud suele pasar si no esta descargado offline o si macOS bloquea el acceso.",
                "Prueba: clic derecho en la carpeta del proyecto > Disponible sin conexion, o copia el proyecto a una carpeta local antes de correr el flujo.",
            ]
        )
    message.append(
        "Si sigue fallando, revisa Full Disk Access / Files and Folders para Terminal o Logic Podcast Automation."
    )
    return "\n".join(message)


def _is_cloud_storage_path(path: Path) -> bool:
    return "CloudStorage" in path.parts
