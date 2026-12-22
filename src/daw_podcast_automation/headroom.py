"""Measure the floating-point mix before the first limiter."""
from __future__ import annotations

import math
from itertools import combinations
from statistics import median


def automatic_trim(peak: float) -> float:
    if peak <= 0:
        return 0.0
    trim = min(0, math.floor((-2 - 20 * math.log10(peak)) * 10) / 10)
    if trim < -24:
        raise ValueError("La suma requiere más de 24 dB de atenuación. Revisa las ganancias del montaje.")
    return trim


class ChannelCheck:
    """Compare aligned, post-fader audio, not filenames or a single shared transient."""

    def __init__(self, plan, rate):
        self.plan = plan
        self.hop = rate // 2
        self.active = [0] * len(plan)
        self.pairs = {}

    def observe(self, block, indices):
        import numpy as np

        if not len(block):
            return
        for start in range(0, block.shape[1] - self.hop + 1, self.hop):
            samples = block[:, start:start+self.hop]
            centered = samples - samples.mean(axis=1, keepdims=True)
            data = centered.reshape(len(block), -1)
            power = data @ data.T / data.shape[1]
            active = np.flatnonzero(power.diagonal() > 10 ** (-65/10)).tolist()
            for i in active:
                self.active[indices[i]] += 1
            for i, j in combinations(active, 2):
                a, b, cross = map(float, (power[i, i], power[j, j], power[i, j]))
                rho = cross / math.sqrt(a*b)
                if abs(rho) < .98:
                    continue
                key = (indices[i], indices[j], rho > 0)
                boost = 10 * math.log10(max(1.e-12, (a + b + 2*cross) / max(a, b)))
                self.pairs.setdefault(key, []).append((min(1., abs(rho)), boost))

    def results(self):
        findings = []
        for (i, j, positive), matches in self.pairs.items():
            # Require sustained agreement across the more active channel, not only the overlap.
            coverage = len(matches) / max(self.active[i], self.active[j])
            if len(matches) < 10 or coverage < .9:
                continue
            findings.append({
                "tracks": [self.plan[k]["id"] for k in (i, j)],
                "names": [self.plan[k]["name"] for k in (i, j)],
                "correlation": round(median(r for r, _ in matches) * (1 if positive else -1), 5),
                "coverage": round(coverage, 4), "seconds": len(matches) * .5,
                "sum_vs_louder_db": round(median(db for _, db in matches), 2),
            })
        return findings
