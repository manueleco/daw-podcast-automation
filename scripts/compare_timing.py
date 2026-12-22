"""Compare local timing of two mixes using normalized waveform correlation."""
import argparse
import subprocess
from pathlib import Path

import numpy as np
from scipy.signal import correlate

from daw_podcast_automation.audio import probe_audio_stream, resolve_media_tool

RATE = 8000


def read(path, start, duration):
    command = [resolve_media_tool("ffmpeg"), "-nostdin", "-v", "error", "-ss", str(start), "-i",
               str(path), "-t", str(duration), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"]
    samples = np.frombuffer(subprocess.check_output(command), dtype="<f4")
    return samples - samples.mean()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("mix", type=Path)
    args = parser.parse_args()
    duration = min(probe_audio_stream(p).duration_seconds for p in (args.reference, args.mix))
    if duration < 20:
        parser.error("Se necesitan al menos 20 segundos.")
    ok = True
    for start in sorted(set([2, min(30, duration/3), duration / 2, duration-16])):
        reference = read(args.reference, start, 10)
        test = read(args.mix, start-2, 14)
        correlation = correlate(test, reference, mode="valid", method="fft")
        peak = int(np.argmax(np.abs(correlation)))
        region = test[peak:peak+len(reference)]
        scale = np.linalg.norm(region) * np.linalg.norm(reference)
        score = float(correlation[peak] / scale) if scale > 0 else 0
        delay = (peak / RATE - 2) * 1000
        print(f"{start:.1f} s   desplazamiento {delay:+.3f} ms   correlacion {score:.3f}")
        ok &= score >= 0.3 and abs(delay) < 10
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
