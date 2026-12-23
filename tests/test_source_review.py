import json
import plistlib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import soundfile as sf

from daw_podcast_automation.clipping import scan_pcm, source_events
from daw_podcast_automation.source_review import _match, audit_reviews, read_audit


class SourceReviewTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.file = self.root / "mic.wav"

    def test_runs_span_blocks_but_not_channels(self):
        audio = np.zeros((140000, 2))
        audio[131070:131075, 0] = 1
        audio[131074, 1] = -1
        audio[131100:131102, 0] = -1
        sf.write(self.file, audio, 48000, subtype="PCM_24")
        report = scan_pcm(self.file, locate=True)
        track = dict(name="mic", trim_start_seconds=0, trim_end_seconds=3, offset_seconds=2)
        a, b = source_events(report, track)
        self.assertEqual((a["samples"], a["longest_run"], b["samples"], b["channel"]), (7, 5, 1, 2))
        self.assertAlmostEqual(a["seconds"], 2 + 131070 / 48000)
        self.assertFalse(report["truncated"])

    def test_trim_and_cut_before_grouping(self):
        audio = np.zeros(4000)
        audio[990:1020] = 1
        audio[2000:2020] = -1
        audio[3000:3010] = 1
        sf.write(self.file, audio, 1000)
        report = scan_pcm(self.file, locate=True)
        track = dict(name="mic", trim_start_seconds=1, trim_end_seconds=3, offset_seconds=2)
        a, b = source_events(report, track, [{"start": 2.005, "end": 3.01}])
        self.assertEqual((a["samples"], b["samples"]), (5, 10))
        self.assertAlmostEqual(b["seconds"], 2.005)

    def test_limit_does_not_change_sample_count(self):
        sf.write(self.file, np.tile([0., 1.], 5000), 16000)
        report = scan_pcm(self.file, locate=True)
        self.assertTrue(report["truncated"])
        self.assertEqual(report["full_scale_samples"], 5000)
        self.assertEqual(len(report["runs"]), 4096)

    def test_reject_repeats_and_isolated_slate(self):
        sample = np.random.default_rng(42).normal(0, .1, 4000)
        self.assertIsNone(_match(np.tile(sample, 2), sample))
        impulse = np.zeros_like(sample)
        impulse[2000] = 1
        self.assertIsNone(_match(impulse, impulse))
        self.assertIsNone(_match(impulse, np.zeros_like(sample)))

    def test_offline_logic_matching_with_two_deliveries(self):
        package = self.root / "Test.logicx"
        alt = package / "Alternatives/000"
        alt.mkdir(parents=True)
        (package / "Resources").mkdir()
        (package / "Resources/ProjectInformation.plist").write_bytes(plistlib.dumps({"ActiveVariant": 0}))
        audio = package / "Media/Audio Files"
        audio.mkdir(parents=True)
        (alt / "MetaData.plist").write_bytes(plistlib.dumps({"AudioFiles": ["Audio Files/mic.wav"]}))
        rate = 16000
        mic = np.random.default_rng(5).normal(0, .06, rate * 8)
        mic[2*rate:2*rate+4] = 1
        mic[6*rate:6*rate+3] = -1
        sf.write(audio/"mic.wav", mic, rate)
        continuous = np.r_[np.zeros(rate), mic] * .6
        reports = []
        for letter, skip in [("P", 4), ("V", 0)]:
            root = self.root / letter
            root.mkdir()
            sf.write(root/"master.wav", continuous[skip*rate:], rate)
            (root/"audio_project.json").write_text(json.dumps(dict(schema_version=2,
                project_type="audio_folder_review_project", tracks=[], timeline={"duration_seconds": 9})))
            cuts = [{"start": 0, "end": skip}] if skip else []
            report = root / "render_report.json"
            report.write_text(json.dumps({"qc": {"cuts": cuts}, "version": letter}))
            reports.append(report)
        cache = self.root / "cache"
        with self.assertRaisesRegex(ValueError, "sin cortes"):
            audit_reviews(package, reports[:1], cache)
        p, v = audit_reviews(package, reports, cache)
        self.assertEqual([x["samples"] for x in v["events"]], [4, 3])
        self.assertEqual((p["removed"], v["removed"]), (1, 0))
        event, = p["events"]
        self.assertAlmostEqual(event["seconds"], 3)
        self.assertAlmostEqual(event["master_peak_dbfs"], -4.44, delta=.01)
        self.assertEqual(read_audit(reports[0], cache), p)
        sf.write(self.root / "P/master.wav", np.zeros(rate), rate)
        self.assertIsNone(read_audit(reports[0], cache))
        with self.assertRaisesRegex(ValueError, "reloj"):
            audit_reviews(package, reports, cache)
