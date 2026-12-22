import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import soundfile as sf

from daw_podcast_automation.audio_folder_project import build_audio_folder_project
from daw_podcast_automation.audio_folder_render import render_audio_folder_master
from daw_podcast_automation.review_audio import review_levels
from daw_podcast_automation.riding import PRESETS, apply_riding, voice_curve


class RidingTests(unittest.TestCase):
    def setUp(self):
        self.track = dict(offset_seconds=1, trim_start_seconds=2, duration_seconds=12,
                          speech_reference_lufs=-26, role="speech", analysis_report="a.json")
        self.windows = []
        for i in range(56):
            level = -34 if i < 22 else -18 if i >= 42 else -26
            self.windows.append(dict(start_seconds=i/4, end_seconds=(i+1)/4, active=True,
                                     classification="music" if 22 <= i < 27 else "speech",
                                     voice_fraction=1, momentary_lufs=level, short_term_lufs=level))

    def test_slope_presets_and_music_boundary(self):
        maxima = []
        for mode, (_, cut, lift, speed) in PRESETS.items():
            x, y = np.array(voice_curve(self.track, self.windows, mode)).T
            self.assertEqual((x[0], x[-1]), (1, 13))
            self.assertTrue((np.diff(x) > 0).all())
            self.assertLessEqual(max(abs(np.diff(y) / np.diff(x))), speed + .01)
            self.assertTrue(-cut <= min(y) < 0 < max(y) <= lift)
            np.testing.assert_array_equal(np.interp(np.linspace(4.5, 5.75, 50), x, y), 0)
            maxima.append(max(y))
        self.assertTrue(maxima[0] < maxima[1] < maxima[2])

    def test_mixed_and_ambiguous_audio(self):
        tracks = [dict(self.track, role=role) for role in ("speech", "auto", "music")]
        plan = [{}, {}, {}]
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/"track-reports").mkdir()
            (folder/"track-reports/a.json").write_text(json.dumps({"windows": self.windows}))
            apply_riding(folder, tracks, plan, "balanced")
            self.assertTrue(plan[0]["ride"])
            self.assertFalse(plan[1]["ride"] or plan[2]["ride"])
            apply_riding(folder, tracks[1:], plan[1:], "balanced")
            self.assertTrue(all(v <= 0 for t, v in plan[1]["ride"]))
            for w in self.windows:
                w["voice_fraction"] = .1
            self.assertFalse(voice_curve(self.track, self.windows, "balanced"))

    def test_instrument_alignment_and_meter(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "episode"
            src.mkdir()
            rate = 16000
            tone = .04 * np.sin(2*np.pi*440*np.arange(rate*8)/rate)
            sf.write(src / "track.wav", tone, rate)
            project = build_audio_folder_project(src, output_root=root/"out").project_folder
            stem = root / "piano.wav"
            sf.write(stem, np.zeros(rate*9), rate)
            with self.assertRaisesRegex(ValueError, "señal"):
                render_audio_folder_master(project, instrument=stem)
            with self.assertRaisesRegex(ValueError, "forma parte"):
                render_audio_folder_master(project, instrument=src / "track.wav")
            sf.write(stem, np.r_[np.zeros(rate*5), tone[:rate*4]], rate)
            mix = render_audio_folder_master(project, instrument=stem, instrument_start=1,
                                             cuts=[[1, 2]], stems=True)
            data, sr = sf.read(project / "stems/002.wav")
            self.assertEqual(len(data), 7*sr)
            self.assertLess(abs(data[:int(2.97*sr)]).max(), 1e-6)
            self.assertGreater(abs(data[3*sr:]).max(), .01)
            levels = review_levels(mix.render_report_path)
            self.assertEqual(levels["master"][:6], [None]*6)
            self.assertEqual(len(levels["master"]), 15)
            self.assertAlmostEqual(levels["master"][-1], -16, delta=5)
            self.assertEqual(len(levels["lanes"]), 1)
