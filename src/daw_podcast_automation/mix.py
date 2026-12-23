from __future__ import annotations

import subprocess
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from pathlib import Path
from statistics import median
from tempfile import TemporaryFile

from .audio import resolve_media_tool
from .edits import QuietDetector
from .headroom import ChannelCheck, automatic_trim


ROLE_GAIN_DB = {"speech": 0.0, "music": -8.0, "sfx": -6.0, "noise": -24.0, "other": -10.0, "auto": 0.0}


def plan_mix(tracks: list[dict], points: list[dict], *, process: bool) -> list[dict]:
    by_id = defaultdict(list)
    for point in points:
        by_id[point["track_id"]].append(point)

    references = [t["speech_reference_lufs"] for t in tracks if t["role"] in {"auto", "speech"}
                  and t["speech_seconds"] >= 5 and -65 < t["speech_reference_lufs"] < -10]
    center = median(references) if references else -24
    # Common headroom before dynamics. The per-speaker correction stays within +/- 4 dB.
    common = min(24, max(-12, -24 - center)) if references else 0
    plan = []
    for track in tracks:
        role = track["role"]
        ref = track["speech_reference_lufs"]
        gain = float(track["gain_db"]) + ROLE_GAIN_DB[role]
        voice = process and role in {"speech", "auto"}
        if process and role == "speech" and track["speech_seconds"] >= 5 and -65 < ref < -10:
            gain += max(-4, min(4, center - ref))
        segments = []
        if voice:
            events = by_id[track["id"]]
            if len(events) % 2:
                raise ValueError("Puntos incompletos. Genera una nueva revision.")
            for first, last in zip(events[::2], events[1::2]):
                if first["role"] != "segment_start" or last["role"] != "segment_end":
                    raise ValueError("Puntos desordenados. Genera una nueva revision.")
                if first["classification"] != "speech" or last["classification"] != "speech":
                    continue
                a, b = first["time_seconds"], last["time_seconds"]
                if b - a < 0.5 or ref <= -65:
                    continue
                amount = max(-4, min(3, first["gain_db"] * 0.7))
                segments.append([a, b, round(amount, 3)])
        filters = []
        if process and role == "speech":
            filters = ["highpass=f=75", "agate=threshold=0.005:ratio=1.5:range=0.56:attack=8:release=280",
                       "acompressor=threshold=0.125:ratio=2:attack=15:release=180"]
        plan.append(dict(id=track["id"], name=track["name"], path=track["path"], role=role,
                         offset_seconds=track["offset_seconds"], duration_seconds=track["duration_seconds"],
                         render_gain_db=round(gain, 3), common_gain_db=round(common if process else 0, 3),
                         filters=filters, speech_segments=segments))
    return plan


def _curve(segments, start, end, rate):
    import numpy as np

    # Breakpoints in episode samples. The ramp returns to unity in every gap.
    times = [start]
    gains = [0.0]
    for a, b, amount in segments:
        left, right = max(start, round(a * rate)), min(end, round(b * rate))
        if right <= left:
            continue
        ramp = min(round(rate * 0.15), (right - left) // 2)
        times.extend([left, left + ramp, right - ramp, right])
        gains.extend([0, amount, amount, 0])
    times.append(end)
    gains.append(0)
    return np.array(times), np.array(gains)


@contextmanager
def _decoder(track, rate, channels, filters=()):
    chain = [f"atrim=start={track['trim_start_seconds']}:end={track['trim_end_seconds']}",
             "asetpts=PTS-STARTPTS", *filters]
    cmd = [resolve_media_tool("ffmpeg"), "-nostdin", "-v", "error", "-xerror",
           "-i", track["absolute_path"], "-map", "0:a:0", "-af",
           ",".join(chain),
           "-ar", str(rate), "-ac", str(channels), "-f", "f32le", "-"]
    with TemporaryFile() as err, subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err) as proc:
        try:
            yield proc.stdout
            while proc.stdout.read(65536):
                pass
            if proc.wait():
                err.seek(0)
                raise ValueError(err.read().decode(errors="replace") or "Error de lectura de audio.")
        finally:
            if proc.poll() is None:
                proc.kill()


@contextmanager
def _encoder(path, rate, channels, filters):
    cmd = [resolve_media_tool("ffmpeg"), "-v", "error", "-n", "-f", "f32le", "-ar", str(rate),
           "-ac", str(channels), "-i", "-", "-af", ",".join(filters), "-c:a", "pcm_s24le", str(path)]
    with TemporaryFile() as err, subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=err) as proc:
        try:
            yield proc.stdin
            proc.stdin.close()
            if proc.wait():
                err.seek(0)
                raise ValueError(err.read().decode(errors="replace") or "Error de mezcla.")
        finally:
            if proc.poll() is None:
                proc.kill()


def _samples(source, frames, channels, padding, name):
    import numpy as np

    pcm = source.read(frames * channels * 4)
    signal = np.frombuffer(pcm, dtype="<f4").reshape(-1, channels)
    if frames - len(signal) > padding:
        raise ValueError(f"Archivo truncado: {name}")
    if not np.isfinite(signal).all():
        raise ValueError(f"Muestras no validas: {name}")
    if len(signal) < frames:
        signal = np.pad(signal, ((0, frames - len(signal)), (0, 0)))
    return signal


def render_mix(folder: Path, tracks: list[dict], plan: list[dict], profile, duration: float,
               *, stems: bool, process: bool, bus_trim_db: float | str = "auto") -> dict:
    import numpy as np
    import soundfile as sf

    rate = profile.sample_rate_hz
    channels = 1 if profile.channel_mode == "mono" else 2
    length = round(duration * rate)
    detector = QuietDetector(rate)
    ceiling = .89
    automatic = bus_trim_db == "auto"
    check = ChannelCheck(plan, rate)
    limiter = f"alimiter=limit={ceiling}:latency=1:level=0"
    maxima = []
    if stems:
        (folder / "stems").mkdir()
    # Filtering confirmed speech in a separate pipe keeps the unprocessed comparison intact.
    with ExitStack() as stack:
        dry = stack.enter_context(_encoder(folder / "before.wav", rate, channels, [limiter]))
        # Keep only the sum on disk. A fixed attenuation must also cover the last attack.
        bus = stack.enter_context(TemporaryFile(dir=folder)) if automatic else None
        wet = stack.enter_context(_encoder(folder / "preview_mix.wav", rate, channels, [limiter]))
        inputs = []
        for index, (track, item) in enumerate(zip(tracks, plan), 1):
            source = stack.enter_context(_decoder(track, rate, channels))
            filtered = None
            if item["filters"]:
                base = item["render_gain_db"] + item["common_gain_db"]
                chain = [f"volume={base:.6f}dB", *item["filters"]]
                filtered = stack.enter_context(_decoder(track, rate, channels, chain))
            start = round(track["offset_seconds"] * rate)
            end = min(length, start + round(track["duration_seconds"] * rate))
            if item.get("ride"):
                times, gains = np.asarray(item["ride"]).T
                curve = (np.rint(times * rate), gains)
            else:
                curve = _curve(item["speech_segments"], start, end, rate)
            stem = None
            if stems:
                name = f"stems/{index:03d}.wav"
                item["stem"] = name
                stem = stack.enter_context(sf.SoundFile(folder / name, "x", rate, channels, subtype="FLOAT"))
            inputs.append((source, filtered, start, end, curve, stem))
            item["clipped_frames"] = 0
            if track["role"] == "instrument":
                item["instrument_peak"] = 0.0

        last_stage = -1
        quiet = longest = 0
        for pos in range(0, length, rate):
            stage = int(pos * 10 / length)
            if stage != last_stage:
                print(f"[stage:mix] Mezcla {stage * 10}%", flush=True)
                last_stage = stage
            stop = min(pos + rate, length)
            detector.begin(stop - pos)
            raw = np.zeros((stop-pos, channels), dtype=np.float32)
            mixed = np.zeros_like(raw)
            active = [i for i, stream in enumerate(inputs) if stream[2] < stop and pos < stream[3]]
            block = np.zeros((len(active), stop-pos, channels), dtype=np.float32)
            rows = iter(block)
            for track, item, stream in zip(tracks, plan, inputs):
                source, filtered, start, end, curve, stem = stream
                a, b = max(pos, start), min(stop, end)
                if b <= a:
                    if stem:
                        stem.write(np.zeros_like(raw))
                    continue
                frames = b - a
                padding = rate * 0.05 if b == end else 0
                signal = _samples(source, frames, channels, padding, track["name"])
                detector.observe(signal, a - pos)
                if track["role"] == "instrument":
                    item["instrument_peak"] = max(item["instrument_peak"], float(np.abs(signal).max()))
                processed = _samples(filtered, frames, channels, padding, track["name"]) if filtered else signal
                item["clipped_frames"] += int(np.count_nonzero(np.any(np.abs(signal) >= 0.99997, axis=1)))
                idx = np.arange(a, b)
                for key, distance in (("fade_in_seconds", idx - start), ("fade_out_seconds", end - idx)):
                    fade = track.get(key, 0)
                    if fade:
                        envelope = np.minimum(1, distance / (rate * fade))[:, None]
                        signal = signal * envelope
                        processed = processed * envelope
                sl = slice(a-pos, b-pos)
                raw[sl] += signal
                gain = 0 if filtered else item["render_gain_db"] + item["common_gain_db"]
                if item["speech_segments"] or item.get("ride"):
                    gain = gain + np.interp(idx, *curve)[:, None]
                output = processed * np.power(10, gain / 20)
                mixed[sl] += output
                row = next(rows)
                row[sl] = output
                if stem:
                    stem.write(row)
            if not np.isfinite(mixed).all():
                raise ValueError("La mezcla contiene muestras no válidas.")
            # A quiet raw take may contain a count-in revealed by gain or riding.
            detector.observe(mixed, 0)
            detector.finish(pos)
            check.observe(block, active)
            peak = float(np.abs(mixed).max())
            if peak > 0:
                frame = pos + int(np.abs(mixed).argmax()) // channels
                maxima.append((frame / rate, peak))
            quiet = quiet + len(raw) if peak < 0.0003 else 0
            longest = max(quiet, longest)
            dry.write(raw.tobytes())
            if automatic:
                bus.write(mixed.tobytes())
            else:
                mixed *= 10 ** (bus_trim_db / 20)
                wet.write(mixed.tobytes())
        highest = max((peak for _, peak in maxima), default=0.)
        if automatic:
            bus_trim_db = automatic_trim(highest)
            print(f"[stage:mix] Ajuste automático de suma: {bus_trim_db:g} dB", flush=True)
            bus.seek(0)
            while chunk := bus.read(rate * channels * 4):
                scaled = np.frombuffer(chunk, dtype="<f4") * 10 ** (bus_trim_db / 20)
                wet.write(scaled.tobytes())
    peaks = []
    block_peaks = []
    for seconds, peak in maxima:
        point = {"seconds": seconds, "dbfs": round(float(20*np.log10(peak)) + bus_trim_db, 2)}
        block_peaks.append(point)
        if peak * 10 ** (bus_trim_db / 20) >= ceiling:
            peaks.append(point)
    detector.close(length)
    for item in plan:
        if item.get("instrument_peak", 1) < 1e-6:
            raise ValueError("El instrumento no tiene señal en el montaje. Revisa la salida y el inicio en Logic.")
    return {"longest_quiet_seconds": round(longest/rate, 3), "ducking_regions": 0,
            "quiet_ranges": detector.ranges, "pre_limiter_peaks": peaks,
            "bus_trim_db": bus_trim_db, "bus_trim_mode": "auto" if automatic else "manual",
            "untrimmed_peak_dbfs": round(float(20*np.log10(highest)), 2) if highest else None,
            "channel_pairs": check.results(), "block_peaks": block_peaks}
