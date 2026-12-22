from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path


def project_root(source: Path) -> Path:
    source = source.expanduser().resolve(strict=True)
    package = next((p for p in (source, *source.parents) if p.suffix.lower() == ".logicx"), None)
    if package:
        return package.parent
    if source.name.lower() == "audio files" and (
        (source.parent / ".musicapps-project-folder").exists() or any(source.parent.glob("*.logicx"))
    ):
        return source.parent
    return source


def deliver(wav: Path, source: Path, title: str) -> Path:
    root = project_root(source)
    destination = root / "bounce-auto"
    if root.name.casefold() == "bounce-auto" or destination.is_symlink():
        raise ValueError("Destino de bounce no valido.")
    destination.mkdir(exist_ok=True)
    if destination.resolve().parent != root:
        raise ValueError("La entrega debe quedar en la carpeta del proyecto.")
    title = title.strip().replace("/", "-").replace(":", "-").replace("\\", "-")
    if not title or any(ord(c) < 32 for c in title):
        raise ValueError("Nombre de entrega no valido.")
    print("[stage:delivery] Guardando WAV en bounce-auto", flush=True)
    with tempfile.TemporaryDirectory(dir=destination, prefix=".lpa-") as staging:
        temp = Path(staging) / "bounce.part"
        with wav.open("rb") as src, temp.open("xb") as tmp:
            shutil.copyfileobj(src, tmp, 1024 * 1024)
            tmp.flush()
            os.fsync(tmp.fileno())
        if wav.stat().st_size != temp.stat().st_size:
            raise OSError("La copia del WAV no se completo.")
        for version in range(1, 10000):
            suffix = "" if version == 1 else f" ({version})"
            path = destination / f"{title}{suffix}.wav"
            try:
                os.link(temp, path)
            except FileExistsError:
                continue
            except OSError:
                # File providers may not support hard links. Reserve the name first.
                try:
                    with path.open("xb"):
                        pass
                except FileExistsError:
                    continue
                try:
                    os.replace(temp, path)
                except BaseException:
                    path.unlink(missing_ok=True)
                    raise
            return path
    raise FileExistsError("Demasiadas versiones del mismo bounce.")
