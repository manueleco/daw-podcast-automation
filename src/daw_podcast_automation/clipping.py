"""Sample headroom checks, independent of the loudness meter."""
from __future__ import annotations

import math
from pathlib import Path


def scan_pcm(path: Path) -> dict:
    import numpy as np
    import soundfile as sf

    peak = full = pos = peak_frame = 0
    first = None
    with sf.SoundFile(path) as audio:
        if not len(audio):
            raise ValueError(f"Audio vacío: {path.name}")
        rate = audio.samplerate
        scale = {"PCM_U8": 7, "PCM_S8": 7, "PCM_16": 15, "PCM_24": 23, "PCM_32": 31}.get(audio.subtype)
        maximum = 1 - 2 ** -scale if scale else 1
        for block in audio.blocks(blocksize=131072, dtype="float64", always_2d=True):
            if not np.isfinite(block).all():
                raise ValueError(f"Muestras no válidas: {path.name}")
            hit = (block <= -1) | (block >= maximum)
            count = int(hit.sum())
            if count and first is None:
                first = (pos + int(hit.argmax()) // audio.channels) / rate
            full += count
            absolute = np.abs(block)
            block_peak = float(absolute.max())
            if block_peak > peak:
                peak = block_peak
                peak_frame = pos + int(absolute.argmax()) // audio.channels
            pos += len(block)
    return {"full_scale_samples": full, "first_full_scale_seconds": first,
            "peak_dbfs": round(20 * math.log10(peak), 4) if peak else None,
            "peak_seconds": peak_frame / rate if peak else None}


def verify_master(path: Path, true_peak: float, ceiling: float) -> dict:
    check = scan_pcm(path)
    if check["full_scale_samples"] or not math.isfinite(true_peak) or true_peak > ceiling:
        raise ValueError(f"Revisa el máster: {check['full_scale_samples']} muestras a escala máxima, "
                         f"pico real {true_peak} dBTP (límite {ceiling} dBTP). No se entregó el audio.")
    return check
