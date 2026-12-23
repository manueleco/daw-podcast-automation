"""Sample headroom checks, independent of the loudness meter."""
from __future__ import annotations

import math
from pathlib import Path

from .edits import project_time


def scan_pcm(path: Path, *, locate=False) -> dict:
    import numpy as np
    import soundfile as sf

    peak = full = pos = peak_frame = 0
    first = None
    runs = []
    tails = {}
    truncated = False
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
            if locate and count and not truncated:
                # Keep the native sample grid. A single plateau can span two read blocks.
                for channel in range(audio.channels):
                    edges = np.flatnonzero(np.diff(hit[:, channel], prepend=False, append=False))
                    for a, b in edges.reshape(-1, 2):
                        start, end = pos + int(a), pos + int(b)
                        previous = tails.get(channel)
                        if previous and previous["end"] == start:
                            previous["end"] = end
                        elif len(runs) < 4096:
                            tails[channel] = dict(channel=channel+1, start=start, end=end)
                            runs.append(tails[channel])
                        else:
                            truncated = True
                            break
                    if truncated:
                        break
            full += count
            absolute = np.abs(block)
            block_peak = float(absolute.max())
            if block_peak > peak:
                peak = block_peak
                peak_frame = pos + int(absolute.argmax()) // audio.channels
            pos += len(block)
    result = {"full_scale_samples": full, "first_full_scale_seconds": first,
              "peak_dbfs": round(20 * math.log10(peak), 4) if peak else None,
              "peak_seconds": peak_frame / rate if peak else None}
    if locate:
        result.update(runs=runs, truncated=truncated, rate=rate, subtype=audio.subtype)
    return result


def source_events(pcm, track, cuts=()):
    """Map only retained samples, before grouping nearby hits on the same channel."""
    rate = pcm["rate"]
    trim = round(track["trim_start_seconds"] * rate)
    stop = round(track["trim_end_seconds"] * rate)
    offset = track["offset_seconds"]
    removed = [(round((c["start"]-offset)*rate)+trim, round((c["end"]-offset)*rate)+trim)
               for c in cuts]
    latest = {}
    events = []
    for run in sorted(pcm["runs"], key=lambda r: r["start"]):
        channel = run["channel"]
        left, right = max(trim, run["start"]), min(stop, run["end"])
        if right <= left:
            continue
        for i in range(len(removed)+1):
            start = max(left, removed[i-1][1]) if i else left
            end = min(right, removed[i][0]) if i < len(removed) else right
            if end <= start:
                continue
            key = channel, i
            item = latest.get(key)
            if not item or start - item["end_frame"] > rate * .05:
                t = offset + (start-trim)/rate
                item = dict(track=track["name"], channel=channel, source_seconds=start/rate,
                            original_seconds=t, seconds=project_time(t, cuts), samples=0,
                            longest_run=0, rate=rate, subtype=pcm["subtype"])
                latest[key] = item
                events.append(item)
            item["end_frame"] = end
            item["samples"] += end-start
            item["longest_run"] = max(item["longest_run"], end-start)
    return events


def locate_peaks(tracks, plan, cuts, master):
    events = []
    for track, item in zip(tracks, plan):
        pcm = item.get("source_pcm", {})
        if "runs" in pcm:
            events.extend(source_events(pcm, track, cuts))
    return measure_events(events, master)


def measure_events(events, master):
    """Inspect one second of the delivered signal, not the pre-limiter bus."""
    import numpy as np
    import soundfile as sf

    events.sort(key=lambda e: e["seconds"])
    if events:
        with sf.SoundFile(master) as audio:
            for event in events:
                index = round(event["seconds"] * audio.samplerate)
                audio.seek(max(0, index - audio.samplerate // 2))
                samples = audio.read(audio.samplerate, always_2d=True)
                peak = float(np.abs(samples).max(initial=0))
                event["master_peak_dbfs"] = round(20*math.log10(peak), 3) if peak else None
    return events


def verify_master(path: Path, true_peak: float, ceiling: float) -> dict:
    check = scan_pcm(path)
    if check["full_scale_samples"] or not math.isfinite(true_peak) or true_peak > ceiling:
        raise ValueError(f"Revisa el máster: {check['full_scale_samples']} muestras a escala máxima, "
                         f"pico real {true_peak} dBTP (límite {ceiling} dBTP). No se entregó el audio.")
    return check
