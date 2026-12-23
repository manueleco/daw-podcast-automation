import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote, urlsplit

import numpy as np
import soundfile as sf

from daw_podcast_automation.performance import export_performance
from daw_podcast_automation.review_export import export_selection, performance_tracks
from daw_podcast_automation.sync_export import export_sync, sync_edits
from daw_podcast_automation.edits import QuietDetector


class PerformanceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.plan = root / "plan.json"
        self.output = root / "take"
        for name, rate, delay in [("mix", 48000, 2), ("mic", 44100, 1)]:
            samples = np.zeros(6 * rate)
            samples[delay * rate:delay * rate + 2 * rate] = .25 * np.cos(
                np.arange(2 * rate) * 2 * np.pi * 440 / rate)
            sf.write(root / (name + ".wav"), samples, rate)
        self.cfg = dict(start=1.5, end=5.5, reference="mix.wav", tracks=[
            dict(name="mic", path="mic.wav", offset_seconds=1, gain_db=0),
            dict(name="copy", path="mix.wav"),
        ])

    def export(self):
        self.plan.write_text(json.dumps(self.cfg))
        return export_performance(self.plan, self.output)

    def test_alignment_and_no_overwrite(self):
        result = self.export()
        self.assertEqual(len(result["tracks"]), 2)
        for item in [*result["tracks"], result["mix"], result["reference"]]:
            audio, rate = sf.read(self.output / item["file"], always_2d=True)
            self.assertEqual(rate, 48000)
            self.assertEqual(len(audio), rate * 4)
            self.assertAlmostEqual(np.flatnonzero(abs(audio[:, 0]) > .1)[0], 24000, delta=1)
        self.assertEqual(len(list((self.output / "Pistas").glob("*.wav"))), 1)
        self.assertEqual(len(list((self.output / "Alternativas").glob("*.wav"))), 1)
        tree = ET.parse(self.output / result["logic_xml"])
        clip, = tree.findall(".//audio")
        self.assertEqual(clip.get("offset"), "0s")
        asset, = tree.findall(".//asset")
        stem = Path(unquote(urlsplit(asset.get("src")).path))
        self.assertEqual(stem.parent, self.output / "Logic")
        self.assertTrue(np.allclose(sf.read(stem)[0], sf.read(self.output / "Composicion.wav")[0], atol=3e-7))
        with self.assertRaises(FileExistsError):
            self.export()

    def test_invalid_span_or_missing_track_cannot_publish(self):
        self.cfg["end"] = 1
        with self.assertRaises(ValueError):
            self.export()
        self.cfg["end"] = 5.5
        self.cfg["tracks"][0]["offset_seconds"] = 3
        with self.assertRaises(ValueError):
            self.export()
        self.assertFalse(self.output.exists())
        self.output = self.output.parent / "Original.logicx" / "inside"
        with self.assertRaises(ValueError):
            self.export()
        self.assertFalse(self.output.parent.exists())

    def test_sync_optional_last_and_clocks(self):
        cuts = [dict(start=0, end=3), dict(start=10, end=15, reason="silence"),
                dict(start=19, end=26), dict(start=35, end=40)]
        edits, marks = sync_edits(48, cuts, 2, offset=4, montage=40, keep_silence=True)
        self.assertEqual(marks, [6])
        self.assertEqual(edits, [[0, 5.52], [23, 30], [39, 48]])
        edits, marks = sync_edits(40, cuts, 2, 36)
        self.assertEqual(marks, [2, 36])
        self.assertEqual(edits[1:], [[10, 15], [19, 26], [36.65, 40]])
        with self.assertRaises(ValueError):
            sync_edits(40, cuts, 30, 2)

    def test_sync_keeps_marks_sample_exact_and_rejects_bad_loudness(self):
        source = self.plan.parent / "master.wav"
        out = self.plan.parent / "sync.wav"
        tone = .1585 * np.sin(np.arange(48000 * 10) * 2 * np.pi * 1000 / 48000)
        sf.write(source, np.column_stack([tone, tone]), 48000, subtype="PCM_24")
        with self.assertRaisesRegex(ValueError, "marca"):
            export_sync(source, out, [[2, 4]], [3])
        result = export_sync(source, out, [[2, 4]], [1, 8])
        self.assertEqual(result["marks"][1]["seconds"], 6)
        self.assertEqual(sf.info(out).frames, 8 * 48000)
        with self.assertRaises(ValueError):
            export_sync(source, out, [], [])
        sf.write(source, np.column_stack([tone, tone]) / 10, 48000, subtype="PCM_24")
        with self.assertRaisesRegex(ValueError, "LUFS"):
            export_sync(source, out.with_name("quiet.wav"), [], [1])

    def test_export_from_review_and_repeated_channels(self):
        folder = self.plan.parent
        tracks = [dict(id=str(n), name=str(n), role="auto", offset_seconds=1,
                       duration_seconds=5, trim_start_seconds=0, absolute_path=str(folder / "mic.wav"),
                       render_gain_db=0) for n in range(2)]
        project = dict(source_folder=str(folder / "input"), tracks=tracks, schema_version=2,
                       project_type="audio_folder_review_project", timeline=dict(duration_seconds=6))
        report = dict(tracks=tracks, master_path=str(folder / "mix.wav"),
                      qc=dict(cuts=[], channel_pairs=[dict(tracks=["0","1"], correlation=.9999, coverage=1)]))
        (folder / "audio_project.json").write_text(json.dumps(project))
        path = folder / "render_report.json"
        path.write_text(json.dumps(report))
        result = export_selection(path, None, folder, "music", 1.5, 5.5)
        self.assertTrue((Path(result["folder"]) / "Logic/Composicion.fcpxml").exists())
        self.assertEqual(len(list((Path(result["folder"]) / "Alternativas").glob("*.wav"))), 1)
        with self.assertRaisesRegex(ValueError, "límite"):
            performance_tracks(project, report, 0, 5, 0)

    def test_processed_count_in_interrupts_quiet(self):
        detector = QuietDetector(48000)
        for i in range(6):
            raw = np.full((48000, 1), .0002)
            detector.begin(len(raw))
            detector.observe(raw, 0)
            detector.observe(raw * (50 if i == 3 else 1), 0)
            detector.finish(48000*i)
        detector.close(6*48000)
        self.assertEqual(detector.ranges, [])
