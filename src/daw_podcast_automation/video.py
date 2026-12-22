"""Restore shared recording handles for a continuous video mix."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from .audio import probe_audio_stream
from .mix import render_mix


def video_plan(tracks, plan):
    inputs = deepcopy(tracks)
    channels = deepcopy(plan)
    sources = [t for t in inputs if t["role"] != "instrument"]
    start = sources[0]["trim_start_seconds"]
    end = max(t["source_duration_seconds"] for t in sources)
    trimmed = any(t["trim_start_seconds"] > 0 or
                  abs(t["trim_end_seconds"] - t["source_duration_seconds"]) > .001 for t in sources)
    if not trimmed:
        return None
    if any(t["offset_seconds"] or abs(t["trim_start_seconds"] - start) > .00001 or
           abs(t["source_duration_seconds"] - end) > .001 or
           abs(t["trim_end_seconds"] - sources[0]["trim_end_seconds"]) > .00001 for t in sources):
        raise ValueError("Para recuperar las palmadas se necesitan canales continuos con los mismos recortes. "
                         "Revisa los inicios o exporta las pistas completas desde Logic.")
    for track, channel in zip(inputs, channels):
        if track["role"] == "instrument":
            # The instrument may start later than the raw recording.
            relative = round(track["trim_start_seconds"] - start, 8)
            track["offset_seconds"] = max(0, -relative)
            track["trim_start_seconds"] = max(0, relative)
            length = probe_audio_stream(Path(track["absolute_path"])).duration_seconds
            track["trim_end_seconds"] = min(length, track["trim_start_seconds"] + end - track["offset_seconds"])
        else:
            track.update(trim_start_seconds=0, trim_end_seconds=track["source_duration_seconds"],
                         fade_in_seconds=0, fade_out_seconds=0)
        track["duration_seconds"] = track["trim_end_seconds"] - track["trim_start_seconds"]
        channel.update(offset_seconds=track["offset_seconds"], duration_seconds=track["duration_seconds"],
                       trim_start_seconds=track["trim_start_seconds"])
        channel["speech_segments"] = [[a+start, b+start, g] for a, b, g in channel["speech_segments"]]
        channel["ride"] = [[t+start, gain] for t, gain in channel.get("ride", [])]
        channel.pop("stem", None)
    return inputs, channels, end, start


def continuous_mix(work: Path, restored, profile, process, bus_trim_db=0.0):
    inputs, channels, duration, start = restored
    print("[stage:video] Recuperando extremos de la grabación para video", flush=True)
    work.mkdir()
    metrics = render_mix(work, inputs, channels, profile, duration, stems=False, process=process,
                         bus_trim_db=bus_trim_db)
    return work / "preview_mix.wav", duration, start, metrics
