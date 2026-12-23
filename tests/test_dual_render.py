import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import soundfile as sf

from daw_podcast_automation.audio_folder_project import build_audio_folder_project
from daw_podcast_automation.audio_folder_render import render_audio_folder_master
from daw_podcast_automation.cli import main
from daw_podcast_automation.clipping import scan_pcm, verify_master
from daw_podcast_automation.editor import cut_master, selection_plan
from daw_podcast_automation.edits import plan_cuts
from daw_podcast_automation.headroom import ChannelCheck, automatic_trim
from daw_podcast_automation.sync_marks import automatic_limits
from daw_podcast_automation.sync_marks import sync_marks
from daw_podcast_automation.video import video_plan


class DualRenderTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / "episode"
        self.source.mkdir()
        self.rate = 16000
        self.wav = self.source / "mic.wav"
        audio = np.zeros(16 * self.rate)
        audio[self.rate] = .35
        audio[15*self.rate] = -.45
        audio[2*self.rate:14*self.rate] = .04 * np.sin(2*np.pi*440*np.arange(12*self.rate)/self.rate)
        sf.write(self.wav, audio, self.rate)

    def test_bus_trim_keeps_dry_reference_and_continuous_video(self):
        x, rate = sf.read(self.wav)
        x[7*rate:8*rate] = .08*np.sin(2*np.pi*880*np.arange(rate)/rate)
        sf.write(self.wav, x, rate)
        folder = build_audio_folder_project(self.source, output_root=self.root/"out").project_folder
        args = dict(video=True, cuts=[[6, 9]], auto_claps=True, intensity="segments")
        config_path = folder / "audio-folder-config.json"
        config = json.loads(config_path.read_text())
        config["bus_trim_db"] = 0
        config_path.write_text(json.dumps(config))
        original = render_audio_folder_master(folder, **args)
        config["bus_trim_db"] = -12
        config_path.write_text(json.dumps(config))
        revised = render_audio_folder_master(folder, **args)
        a = json.loads(original.render_report_path.read_text())
        b = json.loads(revised.render_report_path.read_text())
        self.assertEqual(a["qc"]["bus_trim_db"], 0)
        self.assertEqual(a["qc"]["bus_trim_mode"], "manual")
        self.assertEqual(b["qc"]["bus_trim_db"], -12)
        self.assertEqual(b["video"]["bus_trim_db"], -12)
        self.assertEqual(a["qc"]["cuts"], b["qc"]["cuts"])
        self.assertEqual(b["video"]["cuts"], [])
        self.assertEqual(a["tracks"], b["tracks"])
        self.assertAlmostEqual(a["video"]["max_block_peak"]["dbfs"] - b["video"]["max_block_peak"]["dbfs"], 12, places=1)
        self.assertEqual((original.master_path.parent/"before.wav").read_bytes(),
                         (revised.master_path.parent/"before.wav").read_bytes())
        video, rate = sf.read(revised.video_path)
        master, _ = sf.read(revised.master_path)
        self.assertEqual(len(video), 16*rate)
        self.assertEqual(len(master), round(10.16*rate))
        def magnitude(signal, hz):
            return abs(np.fft.rfft(signal[:, 0])[hz])
        self.assertGreater(magnitude(video[7*rate:8*rate], 880), 100)
        self.assertLess(magnitude(master[4*rate:5*rate], 880), 5)
        for value in (True, 1, -25, "loud"):
            config["bus_trim_db"] = value
            config_path.write_text(json.dumps(config))
            with self.assertRaisesRegex(ValueError, "bus_trim_db"):
                render_audio_folder_master(folder)

    def test_auto_headroom_protects_late_peak_without_changing_stems(self):
        x, rate = sf.read(self.wav)
        x[15*rate] = -.99
        sf.write(self.wav, x, rate)
        sf.write(self.source/"copy.wav", x, rate)
        folder = build_audio_folder_project(self.source, output_root=self.root/"out").project_folder
        result = render_audio_folder_master(folder, process=False, stems=True, cuts=[[14,16]], video=True)
        report = json.loads(result.render_report_path.read_text())
        qc = report["qc"]
        self.assertEqual(qc["bus_trim_mode"], "auto")
        self.assertLess(qc["bus_trim_db"], 0)
        self.assertGreater(qc["untrimmed_peak_dbfs"], 0)
        self.assertEqual(qc["pre_limiter_peaks"], [])
        self.assertEqual(qc["bus_trim_db"], report["video"]["bus_trim_db"])
        self.assertAlmostEqual(report["video"]["max_block_peak"]["dbfs"], -2, delta=.11)
        self.assertAlmostEqual(qc["channel_pairs"][0]["sum_vs_louder_db"], 6.02, places=2)
        self.assertEqual(qc["channel_pairs"][0]["correlation"], 1.)
        stem, _ = sf.read(folder/"stems/001.wav")
        preview, _ = sf.read(folder/"preview_mix.wav")
        self.assertAlmostEqual(abs(preview).max()/abs(stem).max(), 2*10**(qc["bus_trim_db"]/20), places=4)

    def test_channel_check_rejects_short_overlap_silence_and_shared_clap(self):
        plan = [dict(id=str(n), name=str(n)) for n in range(5)]
        check = ChannelCheck(plan, 1000)
        x, y = np.random.default_rng(42).normal(0, .1, (2, 1000, 1))
        for i in range(10):
            check.observe(np.stack([x, -x, x if i == 0 else y, x*0]), [0,2,3,4])
        for _ in range(10):
            check.observe(np.stack([x]), [1])
        for _ in range(5):
            check.observe(np.stack([x, x]), [0,1])
        self.assertFalse(check.results())
        for _ in range(60):
            check.observe(np.stack([x,-x]), [0,2])
        pair, = check.results()
        self.assertEqual(pair["tracks"], ["0","2"])
        self.assertEqual(pair["correlation"], -1)
        self.assertEqual(automatic_trim(.4), 0)
        with self.assertRaisesRegex(ValueError, "24 dB"):
            automatic_trim(20)

    def test_bad_cuts_fail_before_mixing(self):
        folder = build_audio_folder_project(self.source, output_root=self.root/"out").project_folder
        with patch("daw_podcast_automation.audio_folder_render.render_mix") as render:
            with self.assertRaisesRegex(ValueError, "Corte"):
                render_audio_folder_master(folder, cuts=[[1, 23]])
            render.assert_not_called()

    def test_automatic_platform_edges_and_repeated_player_edits(self):
        folder = build_audio_folder_project(self.source, output_root=self.root/"out").project_folder
        result = render_audio_folder_master(folder, video=True, auto_claps=True)
        report = json.loads(result.render_report_path.read_text())
        self.assertEqual([c["clap_seconds"] for c in report["qc"]["cuts"]], [1, 15])
        self.assertEqual(report["video"]["cuts"], [])
        self.assertEqual(sf.info(result.video_path).frames, 16*48000)
        self.assertEqual(report["qc"]["master_pcm"]["full_scale_samples"], 0)
        self.assertEqual(report["video"]["master_pcm"]["full_scale_samples"], 0)
        self.assertEqual(report["tracks"][0]["source_pcm"]["full_scale_samples"], 0)
        self.assertEqual(sf.info(result.master_path).frames, 1316*480)
        files = [self.wav, result.video_path, result.master_path, result.render_report_path]
        original = [f.read_bytes() for f in files]
        edit = cut_master(result.render_report_path, 4, 6, False)
        for name in ("master.wav", "before.wav"):
            self.assertEqual(sf.info(edit/name).frames, 1116*480)
        edited = json.loads((edit/"render_report.json").read_text())
        self.assertEqual([c["reason"] for c in edited["qc"]["cuts"]], ["clap", "manual", "clap"])
        self.assertNotIn("video", edited)
        self.assertNotIn("delivery_path", edited)
        again = cut_master(edit/"render_report.json", 3, 10, True)
        self.assertEqual(again.parent, folder)
        self.assertEqual(sf.info(again/"master.wav").frames, 5*48000)
        second = json.loads((again/"render_report.json").read_text())
        self.assertEqual([c["at"] for c in second["qc"]["cuts"]], [0, 1, 5])
        self.assertEqual([f.read_bytes() for f in files], original)
        with patch("daw_podcast_automation.editor.measure_loudness", side_effect=ValueError("QC")):
            with self.assertRaisesRegex(ValueError, "QC"):
                cut_master(result.render_report_path, 2, 5, True)
        self.assertEqual(set(folder.glob("render-*/")), {edit, again})

    def test_decay_and_early_voice(self):
        track = dict(role="speech", path="mic.wav", absolute_path=str(self.wav), offset_seconds=0,
                     source_duration_seconds=16, trim_start_seconds=0, trim_end_seconds=16)
        rate = self.rate
        x = np.zeros(16*rate)
        x[rate] = .8
        t = np.arange(rate)/rate
        x[rate+1:2*rate+1] = .045*np.sin(2*np.pi*510*t)*np.exp(-14*t)
        x[2*rate:3*rate] = .08*np.sin(2*np.pi*240*t)
        sf.write(self.wav, x, rate)
        marks = sync_marks([track])
        self.assertGreater(marks["cut_start"], 1.4)
        self.assertLess(marks["cut_start"], 1.95)
        # A separate mic starts talking before the room has gone quiet.
        early = self.source/"early.wav"
        x[int(1.2*rate):int(2.2*rate)] = .04*np.sin(2*np.pi*220*t)
        sf.write(early, x, rate)
        marks = sync_marks([track, dict(track, absolute_path=str(early))], corroborate=True)
        self.assertEqual(marks["start"], 1)
        self.assertIsNone(marks["cut_start"])

    def test_source_peaks_follow_delivery_and_manual_edits(self):
        x, rate = sf.read(self.wav)
        x[rate:rate+3] = 1
        x[7*rate:7*rate+2] = -1
        sf.write(self.wav, x, rate)
        folder = build_audio_folder_project(self.source, output_root=self.root/"out").project_folder
        result = render_audio_folder_master(folder, process=False, video=True, cuts=[[0, 2]])
        report = json.loads(result.render_report_path.read_text())
        self.assertEqual([e["seconds"] for e in report["video"]["source_peaks"]], [1, 7])
        retained, = report["qc"]["source_peaks"]
        self.assertEqual(retained["seconds"], 5)
        self.assertEqual(retained["longest_run"], 2)
        self.assertLess(retained["master_peak_dbfs"], 0)
        edited = cut_master(result.render_report_path, 6, 8, False)
        self.assertFalse(json.loads((edited/"render_report.json").read_text())["qc"]["source_peaks"])

    def test_full_scale_is_checked_per_sample_and_channel(self):
        samples = np.zeros((140000, 2))
        samples[131073, 1] = 1
        samples[-1, 0] = -1
        for subtype in ("PCM_16", "PCM_24", "PCM_32", "FLOAT"):
            sf.write(self.wav, samples, self.rate, subtype=subtype)
            report = scan_pcm(self.wav)
            self.assertEqual(report["full_scale_samples"], 2)
            self.assertEqual(report["first_full_scale_seconds"], 131073/self.rate)
            with self.assertRaises(ValueError):
                verify_master(self.wav, -1.5, -1)
        sf.write(self.wav, samples*.83, self.rate, subtype="PCM_24")
        with self.assertRaises(ValueError):
            verify_master(self.wav, -.8, -1)
        self.assertEqual(verify_master(self.wav, -1.2, -1)["full_scale_samples"], 0)

    def test_no_automatic_cuts_on_mismatch_or_explicit_trim(self):
        track = dict(role="speech", path="mic.wav", absolute_path=str(self.wav), offset_seconds=0,
                     source_duration_seconds=16, trim_start_seconds=0, trim_end_seconds=16)
        self.assertFalse(automatic_limits([dict(track, trim_start_seconds=1)], 16, []))
        with patch("daw_podcast_automation.sync_marks._candidate", side_effect=[
                (.8, 1), (.9, 1.2), (.7, 15), None]):
            self.assertFalse(automatic_limits([track, track], 16, []))
        limits = automatic_limits([track, track], 16, [])
        cuts, _ = plan_cuts(16, [], False, [[0, 2]], 48000, limits)
        self.assertEqual([c["reason"] for c in cuts], ["manual", "clap"])

    def test_invalid_or_empty_selection(self):
        prior, _ = plan_cuts(16, [], False, [[3, 6]], 48000)
        for a, b in [(float("nan"), 3), (3, 4), (0, 16), (-1, 2), (2, 1)]:
            with self.assertRaises(ValueError):
                selection_plan(16, prior, a, b, False, 48000)
        applied, cuts, _, expected = selection_plan(16, prior, 5, 9, False, 48000)
        self.assertEqual((applied[0]["start"], applied[0]["end"]), (3, 6))
        self.assertEqual((cuts[0]["start"], cuts[0]["end"], expected), (3, 9, 10))

    def test_confirmed_handles_and_segment_preset(self):
        config = self.root / "config.json"
        config.write_text(json.dumps({"tracks": [dict(id="mic", role="auto", path="mic.wav",
                                                     trim_start_seconds=2, trim_end_seconds=14, offset_seconds=0)]}))
        folder = build_audio_folder_project(self.source, config_path=config, output_root=self.root/"out").project_folder
        path = folder / "audio_project.json"
        project = json.loads(path.read_text())
        project["tracks"][0]["speech_reference_lufs"] = -30
        project["automation_draft"]["points"] = [
            dict(role="segment_"+role, track_id="mic", classification="speech", time_seconds=t, gain_db=2)
            for role, t in (("start", 2), ("end", 4))]
        path.write_text(json.dumps(project))
        result = render_audio_folder_master(folder, intensity="segments", video=True, cuts=[[5,6]], project_bounce=True)
        report = json.loads(result.render_report_path.read_text())
        self.assertEqual(report["tracks"][0]["speech_segments"], [[2,4,1.4]])
        self.assertEqual(report["qc"]["speech_adjustments"], 1)
        self.assertEqual(report["video"]["cuts"], [])
        self.assertEqual(report["video"]["montage_start_seconds"], 2)
        self.assertEqual(sf.info(result.master_path).frames, 11*48000)
        data, sr = sf.read(result.video_path)
        self.assertEqual(len(data), 16*sr)
        for t in (1, 15):
            self.assertGreater(abs(data[sr*t-20:sr*t+20]).max(), .1)
        self.assertEqual(result.video_delivery_path.read_bytes(), result.video_path.read_bytes())
        self.assertNotEqual(result.video_delivery_path, result.delivery_path)
        self.assertEqual(len(list((self.source/"bounce-auto").glob("*.wav"))), 2)

    def test_untrimmed_continuous_mix_survives_cut_and_further_render(self):
        folder = build_audio_folder_project(self.source, output_root=self.root/"out").project_folder
        first = render_audio_folder_master(folder, video=True, cuts=[[5,7]])
        self.assertEqual(sf.info(first.video_path).frames, 16*48000)
        self.assertEqual(sf.info(first.master_path).frames, 14*48000)
        repeat = render_audio_folder_master(folder, video=True)
        self.assertNotEqual(first.video_path, repeat.video_path)
        self.assertEqual(repeat.master_path.read_bytes(), repeat.video_path.read_bytes())

    def test_unaligned_trims_fail_and_instrument_offset_is_preserved(self):
        mic = dict(role="speech", offset_seconds=0, trim_start_seconds=2, trim_end_seconds=14,
                   source_duration_seconds=16)
        with self.assertRaises(ValueError):
            video_plan([mic, dict(mic, trim_start_seconds=1)], [{}, {}])
        instrument = dict(role="instrument", absolute_path=str(self.wav), trim_start_seconds=1)
        item = dict(speech_segments=[[2, 4, .5]], ride=[[1, 2]])
        inputs, channels, duration, offset = video_plan([mic, instrument], [item, dict(speech_segments=[])])
        self.assertEqual(inputs[1]["offset_seconds"], 1)
        self.assertEqual(inputs[1]["trim_start_seconds"], 0)
        self.assertEqual(channels[0]["ride"], [[3,2]])
        self.assertEqual(channels[0]["speech_segments"], [[4,6,.5]])
        self.assertEqual(item["ride"], [[1,2]])
        self.assertEqual((duration, offset), (16,2))

    def test_inspection_is_json_and_never_trims(self):
        output = io.StringIO()
        with patch.object(sys, "argv", ["lpa", "inspect-episode", "--source", str(self.source), "--sync-marks"]):
            with redirect_stdout(output):
                self.assertEqual(main(), 0)
        data = json.loads(output.getvalue())
        self.assertEqual(data["duration_seconds"], 16)
        self.assertEqual(data["sync_candidates"]["start"], 1)
        self.assertEqual(data["sync_candidates"]["end"], 15)
        self.assertNotIn(str(self.root), output.getvalue())
        self.assertEqual(list(self.source.iterdir()), [self.wav])
        self.assertEqual(sf.info(self.wav).frames, self.rate*16)
        sf.write(self.wav, np.zeros(16*self.rate), self.rate)
        track = dict(role="auto", path="mic.wav", absolute_path=str(self.wav), offset_seconds=0,
                     source_duration_seconds=16)
        marks = sync_marks([track])
        self.assertIsNone(marks["start"])
        self.assertIsNone(marks["end"])
