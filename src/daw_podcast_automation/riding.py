"""Smooth dialogue gain on the uncut project clock."""
from __future__ import annotations

import json
import math
from pathlib import Path

# strength, maximum cut, maximum lift, maximum dB per second
PRESETS = {"natural": (0.38, 3.0, 2.0, 3.0),
           "balanced": (0.65, 5.0, 3.5, 5.0),
           "intensive": (0.85, 7.0, 5.0, 7.0)}


def voice_curve(track, windows, intensity, *, conservative=False):
    import numpy as np
    from scipy.ndimage import gaussian_filter1d

    strength, cut, lift, speed = PRESETS[intensity]
    if conservative:
        strength *= 0.45
        lift = 0.0
    start = track["offset_seconds"]
    end = start + track["duration_seconds"]
    shift = start - track["trim_start_seconds"]
    ref = track["speech_reference_lufs"]
    if ref is None or not -65 < ref < -10:
        return []
    sliced = [w for w in windows if w["end_seconds"] + shift > start and w["start_seconds"] + shift < end]
    if not sliced:
        return []
    step = max(0.05, sliced[0]["end_seconds"] - sliced[0]["start_seconds"])
    times, levels, eligible = [], [], []
    for w in sliced:
        times.append((w["start_seconds"] + w["end_seconds"]) / 2 + shift)
        fast, slow = w["momentary_lufs"], w["short_term_lufs"]
        is_voice = (w["active"] and w["classification"] == "speech"
                    and w["voice_fraction"] >= (0.88 if conservative else 0.6)
                    and fast is not None and slow is not None and fast > ref - 13)
        eligible.append(is_voice)
        # Momentary energy prevents trailing three-second silence from boosting the next word.
        levels.append(0.75 * fast + 0.25 * slow if is_voice else ref)
    valid = np.array(eligible)
    if not valid.any():
        return []
    values = np.asarray(levels)
    target = float(np.median(values[valid]))
    den = gaussian_filter1d(valid.astype(float), 0.55 / step, mode="constant")
    delta = gaussian_filter1d(target - values, 0.55 / step, mode="constant") / np.maximum(den, 0.25)
    requested = np.clip(strength * delta, -cut, lift)
    requested[~valid] = 0
    requested *= np.minimum(1, den / 0.6)
    requested = gaussian_filter1d(requested, 0.21 / step, mode="constant")
    requested[~valid] = 0
    # Insert unity at the exact edges of each voice run, then limit both slopes.
    points = [[start, 0.0]]
    for i, (t, value) in enumerate(zip(times, requested)):
        if not valid[i] or not start < t < end:
            continue
        if not i or not valid[i - 1]:
            left = max(start, sliced[i]["start_seconds"] + shift)
            if left > points[-1][0]:
                points.append([left, 0.0])
        points.append([t, float(value)])
        if i + 1 == len(times) or not valid[i + 1]:
            points.append([min(end, sliced[i]["end_seconds"] + shift), 0.0])
    if points[-1][0] < end:
        points.append([end, 0.0])
    for seq in (points, points[::-1]):
        for (t, prev), point in zip(seq, seq[1:]):
            maximum = speed * abs(point[0] - t)
            if prev * point[1] < 0:
                maximum *= 0.5
            else:
                maximum += abs(prev)
            point[1] = math.copysign(min(abs(point[1]), maximum), point[1])
    if not any(abs(v) >= 0.001 for _, v in points):
        return []
    return [[round(t, 6), round(v, 3)] for t, v in points]


def apply_riding(folder: Path, tracks, plan, intensity):
    if intensity not in PRESETS:
        raise ValueError("Intensidad de voz no válida.")
    dedicated = any(t["role"] == "speech" for t in tracks)
    for t, item in zip(tracks, plan):
        item["speech_segments"] = []
        item["ride"] = []
        if t["role"] != "speech" and (dedicated or t["role"] != "auto"):
            continue
        report = folder / "track-reports" / Path(t["analysis_report"]).name
        if not report.is_file():
            raise ValueError("Falta el análisis de pista. Analiza el montaje de nuevo.")
        windows = json.loads(report.read_text(encoding="utf-8"))["windows"]
        item["ride"] = voice_curve(t, windows, intensity, conservative=t["role"] == "auto")
