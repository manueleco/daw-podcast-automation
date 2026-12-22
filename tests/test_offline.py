import errno
import json
import plistlib
import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import soundfile as sf

from daw_podcast_automation.analyze import analyze_track
from daw_podcast_automation.arrangement import _position
from daw_podcast_automation.audio_folder_project import build_audio_folder_project, inspect_folder, _place_report
from daw_podcast_automation.audio_folder_render import _publish, render_audio_folder_master
from daw_podcast_automation.batch import run_batch
from daw_podcast_automation.fs import copy_logic_project
from daw_podcast_automation.delivery import deliver
from daw_podcast_automation.edits import plan_cuts, review_markers, technical_breaks
from daw_podcast_automation.mix import _curve, plan_mix


class OfflineTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / "episode"
        self.source.mkdir()
        self.out = self.root / "output"

    def tone(self, name="audio.wav", seconds=6, volume=0.1):
        path = self.source / name
        time = np.arange(16000 * seconds) / 16000
        sf.write(path, volume * np.sin(2 * np.pi * 440 * time), 16000)
        return path

    def build(self, **kw):
        return build_audio_folder_project(self.source, output_root=self.out, **kw).project_folder

    def test_external_volume_preserves_continuous_mix_and_existing_destination(self):
        source = self.tone()
        copy = self.root / "video.wav"
        with patch("os.link", side_effect=OSError(errno.ENOTSUP, "no hard links")):
            _publish(source, copy, keep_source=True)
            self.assertEqual(source.read_bytes(), copy.read_bytes())
            with self.assertRaises(FileExistsError):
                _publish(source, copy)
            self.assertTrue(source.exists())
            _publish(source, self.root / "mix.wav")
            self.assertFalse(source.exists())

    def test_technical_breaks_need_cues_silence_and_opt_in(self):
        path = self.root / "transcript.json"
        gaps = [[23, 45], [50, 59]]
        self.assertEqual(technical_breaks(path, 90, gaps), [])
        start = dict(start=12, end=15, text="Hay un problema con mi vídeo.")
        resume = dict(start=61, end=63, text="¡Regresamos!")
        path.write_text(json.dumps({"segments": [start, resume]}))
        self.assertFalse(technical_breaks(path, 90, []))
        pairs = technical_breaks(path, 90, gaps)
        cuts, remaining = plan_cuts(90, gaps, True, [], 48000, breaks=pairs)
        self.assertEqual(remaining, 41)
        self.assertEqual(cuts[0]["reason"], "technical")
        self.assertEqual(plan_cuts(90, gaps, False, [], 48000, breaks=pairs), ([], 90))
        manual, _ = plan_cuts(90, gaps, True, [[15, 60]], 48000, breaks=pairs)
        self.assertEqual([c["reason"] for c in manual], ["manual"])
        path.write_text(json.dumps([start]))
        self.assertFalse(technical_breaks(path, 90, gaps))
        path.write_text(json.dumps([resume, start]))
        with self.assertRaises(ValueError):
            technical_breaks(path, 90, gaps)

    def test_positions(self):
        path = self.source / "header.aif"
        data = struct.pack(">H", 3)
        for i, (name, sample) in enumerate([(b"Start", 100), (b"End", 900), (b"Timestamp: 2000", 0)]):
            data += struct.pack(">HIB", i+1, sample, len(name)) + name
            data += bytes(len(data) % 2)
        path.write_bytes(b"FORM" + bytes(4) + b"AIFFMARK" + struct.pack(">I", len(data)) + data)
        self.assertEqual(_position(path, 1000, 1), (2.1, 0.1, 0.9, "aiff"))
        path.write_bytes(b"RIFF" + bytes(4) + b"WAVEbext" + struct.pack("<I", 346)
                         + bytes(338) + struct.pack("<Q", 48000))
        self.assertEqual(_position(path, 48000, 3), (1, 0, 3, "bwf"))

    def test_global_marker_and_automation(self):
        track = dict(name="A", index=1, id="a", role="auto", offset_seconds=5,
                     trim_start_seconds=2, trim_end_seconds=7)
        report = {"markers": [{"start_seconds": 1, "end_seconds": 4}],
                  "automation_draft": {"volume_points": [{"time_seconds": 3}, {"time_seconds": 8}]}}
        events, points = _place_report(report, track)
        self.assertEqual((events[0]["start_seconds"], events[0]["end_seconds"]), (5, 7))
        self.assertEqual([p["time_seconds"] for p in points], [6, 10])

    def test_speech_not_music(self):
        track = dict(name="a", id="a", path="a.wav", role="auto", offset_seconds=0, duration_seconds=5,
                     gain_db=0, speech_seconds=5, speech_reference_lufs=-21)
        points = [dict(track_id="a", classification="speech", role="segment_" + label, time_seconds=t,
                       gain_db=10) for label, t in [("start", 1), ("end", 3)]]
        plan = plan_mix([track], points, process=True)[0]
        self.assertEqual(plan["speech_segments"], [[1, 3, 3]])
        curve = _curve(plan["speech_segments"], 0, 5000, 1000)
        np.testing.assert_allclose(np.interp([0, 1000, 1075, 2000, 3000], *curve), [0, 0, 1.5, 3, 0])
        self.assertFalse(plan_mix([track], points, process=False)[0]["speech_segments"])
        track["role"] = "speech"
        self.assertFalse(any(f.startswith("deesser") for f in plan_mix([track], points, process=True)[0]["filters"]))
        track["role"] = "music"
        self.assertFalse(plan_mix([track], points, process=True)[0]["speech_segments"])

    def test_missing_positions_require_review(self):
        self.tone("a#01.wav")
        self.tone("a#02.wav", 2)
        self.assertTrue(inspect_folder(self.source)["warning"])
        with self.assertRaisesRegex(ValueError, "tomas"):
            self.build()
        config = self.root / "config.json"
        config.write_text(json.dumps({"tracks": [{"path": "a#01.wav", "offset_seconds": 0},
                                                  {"path": "a#02.wav", "offset_seconds": 6}]}))
        self.assertEqual(inspect_folder(self.source, config)["duration_seconds"], 8)
        project = self.build(config_path=config)
        mix = render_audio_folder_master(project, stems=True)
        stem, rate = sf.read(project / "stems/002.wav")
        self.assertEqual(len(stem), 8 * rate)
        self.assertFalse(stem[:6*rate].any())
        self.assertTrue(stem[6*rate:].any())
        self.assertLessEqual(mix.final_true_peak_dbtp, -1)

    def test_originals(self):
        path = self.tone()
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            analyze_track(path, report_path=path)
        with self.assertRaises(ValueError):
            build_audio_folder_project(self.source, output_root=self.source / "child")
        package = self.root / "a.logicx"
        package.mkdir()
        (package / "voice.wav").symlink_to(path)
        with self.assertRaises(ValueError):
            copy_logic_project(package, package / "child")
        copy = copy_logic_project(package, self.root / "a improved.logicx")
        (copy / "voice.wav").write_bytes(b"copy only")
        self.assertEqual(path.read_bytes(), before)
        with self.assertRaises(FileExistsError):
            copy_logic_project(package, copy)

    def test_render_and_recheck(self):
        path = self.tone("mic.wav")
        self.assertEqual(inspect_folder(self.source)["tracks"][0]["role"], "auto")
        before = path.read_bytes()
        config = self.root / "voices.json"
        config.write_text(json.dumps({"tracks": [{"path": "mic.wav", "role": "speech"}]}))
        project = self.build(config_path=config)
        with self.assertRaises(ValueError):
            render_audio_folder_master(project, output_path=path)
        first = render_audio_folder_master(project)
        master = first.master_path.read_bytes()
        self.assertAlmostEqual(first.final_integrated_lufs, -16, delta=0.5)
        self.assertEqual(sf.info(first.master_path).channels, 2)
        second = render_audio_folder_master(project, profile_name="podcast-mono", process=False)
        self.assertAlmostEqual(second.final_integrated_lufs, -19, delta=0.5)
        self.assertEqual(sf.info(second.master_path).channels, 1)
        self.assertEqual(first.master_path.read_bytes(), master)
        self.assertNotEqual(first.master_path, second.master_path)
        self.assertEqual(path.read_bytes(), before)
        self.tone("mic.wav", 3)
        with self.assertRaisesRegex(ValueError, "Cambio"):
            render_audio_folder_master(project)

    def test_logic_media(self):
        project = self.source / "Demo.logicx"
        (project / "Resources").mkdir(parents=True)
        metadata = project / "Alternatives/002"
        metadata.mkdir(parents=True)
        (self.source / ".musicapps-project-folder").touch()
        (project / "Resources/ProjectInformation.plist").write_bytes(
            plistlib.dumps({"ActiveVariant": 2, "VariantNames": {"2": "Edit"}}))
        (metadata / "MetaData.plist").write_bytes(
            plistlib.dumps({"AudioFiles": ["Audio Files/mic.wav"], "UnusedAudioFiles": ["Audio Files/out.wav"]}))
        (self.source / "Audio Files").mkdir()
        self.tone("Audio Files/mic.wav")
        self.tone("Audio Files/out.wav")
        for root in (self.source, project, self.source / "Audio Files"):
            result = inspect_folder(root)
            self.assertEqual(len(result["tracks"]), 1)
            self.assertEqual(result["logic"]["name"], "Edit")
            self.assertIn("Mute", result["warning"])
        with self.assertRaisesRegex(ValueError, "Mute"):
            self.build()
        config = self.root / "manual.json"
        config.write_text(json.dumps({"tracks": [{"path":"Audio Files/mic.wav"},
                                                  {"path":"Audio Files/out.wav", "muted":True}]}))
        self.assertEqual(len(inspect_folder(self.source, config)["tracks"]), 1)

    def test_saved_device_is_only_a_hint_for_the_active_alternative(self):
        package = self.source / "Demo.logicx"
        (package / "Resources").mkdir(parents=True)
        (package / "Resources/ProjectInformation.plist").write_bytes(plistlib.dumps({"ActiveVariant": 1}))
        for variant in ("000", "001"):
            (package / "Alternatives" / variant).mkdir(parents=True)
        self.tone("mic.wav")
        field = b"Scarlett 2i2 4th Gen".ljust(64, b"\x00")
        (package / "Alternatives/000/ProjectData").write_bytes(field * 2)
        active = package / "Alternatives/001/ProjectData"
        active.write_bytes(field)
        before = inspect_folder(self.source)
        self.assertNotIn("interface_hint", before["logic"])
        active.write_bytes(b"header" + field + b"Scarlett 2i2 4th Gen\x00next")
        after = inspect_folder(self.source)
        self.assertEqual(after["logic"]["interface_hint"], "Scarlett 2i2 4th Gen")
        self.assertIn("Scarlett", after["warning"])
        self.assertFalse(after["logic"]["mute_verified"])
        self.assertEqual(before["tracks"], after["tracks"])
        active.write_bytes(field * 2 + b"Scarlett 4i4 3rd Gen".ljust(64, b"\x00") * 2)
        self.assertNotIn("interface_hint", inspect_folder(self.source)["logic"])

    def test_bounce_destination(self):
        wav = self.tone()
        project = self.source / "Demo.logicx"
        project.mkdir()
        one = deliver(wav, project, "Audio")
        two = deliver(wav, self.source, "Audio")
        self.assertEqual(one, self.source / "bounce-auto/Audio.wav")
        self.assertNotEqual(one, two)
        self.assertEqual(one.read_bytes(), wav.read_bytes())
        self.assertEqual(len(inspect_folder(self.source)["tracks"]), 1)
        with self.assertRaises(ValueError):
            inspect_folder(one.parent)
        other = self.root / "other"
        other.mkdir()
        (other / "bounce-auto").symlink_to(self.source)
        with self.assertRaises(ValueError):
            deliver(wav, other, "Audio")

    def test_synchronized_quiet_edit(self):
        path = self.tone(seconds=16)
        data, sr = sf.read(path)
        data[3*sr:12*sr] = 0
        sf.write(path, data, sr)
        data[3*sr:5*sr] = 0.25
        sf.write(self.source / "second.wav", data, sr)
        project = self.build()
        summary = render_audio_folder_master(project, stems=True, shorten=True, project_bounce=True)
        report = json.loads(summary.render_report_path.read_text())
        cut, = report["qc"]["cuts"]
        self.assertGreaterEqual(cut["start"], 6)
        self.assertLessEqual(cut["end"], 11)
        self.assertEqual(summary.delivery_path.read_bytes(), summary.master_path.read_bytes())
        frames = {sf.info(f).frames for f in project.rglob("*.wav")}
        self.assertEqual(len(frames), 1)
        self.assertAlmostEqual(frames.pop()/48000, 11, delta=0.15)
        markers = review_markers([dict(start_seconds=10, end_seconds=11)], [dict(start=3, end=9, at=3, reason="manual")])
        self.assertEqual(markers[-1]["start_seconds"], 4)
        with self.assertRaises(ValueError):
            plan_cuts(12, [], False, [[2,6],[4,7]], 48000)

    def test_silent_batch_continues(self):
        self.tone(volume=0)
        folder = self.build()
        self.source = self.root / "second"
        self.source.mkdir()
        self.tone()
        report, records = run_batch([folder, self.source], output_root=self.out, profile_name="podcast-stereo")
        self.assertEqual(records[0]["status"], "error")
        self.assertIn("silenciosa", records[0]["error"])
        self.assertFalse((folder / "master.wav").exists())
        self.assertEqual(records[1]["status"], "passed")
        self.assertEqual(len(json.loads(report.read_text())["episodes"]), 2)
