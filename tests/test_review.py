import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, MagicMock

import numpy as np
import soundfile as sf

from daw_podcast_automation.logic_tracks import inspect_window, read_headers, project_window
from daw_podcast_automation.review_audio import timeline_id, waveform
from daw_podcast_automation.playback import Transport


class PlaybackTest(unittest.TestCase):
    def test_long_playback_and_source_switch(self):
        with TemporaryDirectory() as temp, patch("daw_podcast_automation.playback.open_player") as factory:
            root = Path(temp)
            for name in ("render_report.json", "master.wav", "before.wav"):
                (root / name).touch()
            master, before = MagicMock(), MagicMock()
            factory.side_effect = [master, before]
            for player in (master, before):
                player.duration.return_value = 4200.0
                player.currentTime.return_value = 3850.0
                player.isPlaying.return_value = False
                player.volume.return_value = 0.0
            report = str(root / "render_report.json")
            transport = Transport()
            transport.control("volume", volume=0.0)
            self.assertEqual(transport.control("load", report, seconds=3850)["duration"], 4200)
            master.setCurrentTime_.assert_called_with(3850)
            master.play.assert_not_called()
            master.isPlaying.return_value = True
            self.assertTrue(transport.control("play")["playing"])
            transport.control("load", report, "before", seconds=3850)
            master.pause.assert_called_once()
            before.setVolume_.assert_called_with(0.0)
            before.play.assert_not_called()
            before.isPlaying.return_value = True
            info = transport.control("load", report, "before", seconds=90, autoplay=True)
            self.assertTrue(info["playing"])
            before.setCurrentTime_.assert_called_with(90)
            before.play.assert_called_once()
            master.play.assert_called_once()
            with self.assertRaises(ValueError):
                transport.control("volume", volume=2)
            with self.assertRaises(ValueError):
                transport.control("seek", seconds=float("nan"))


class WaveformTest(unittest.TestCase):
    def test_both_channels_and_partial_blocks(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "master.wav"
            audio = np.zeros((262149, 2))
            audio[0, 0] = -0.5
            audio[131072, 1] = -0.75
            audio[-1, 0] = 0.125
            sf.write(path, audio, 44100)
            self.assertEqual(waveform(path, 5), [500, 0, 750, 0, 125])
            with patch("soundfile.SoundFile", side_effect=AssertionError("expected cached waveform")):
                self.assertEqual(waveform(path, 5), [500, 0, 750, 0, 125])
            sf.write(path, np.array([-.25, .75]), 44100)
            self.assertEqual(waveform(path, 5), [250, 750])

    def test_same_mix_clock_only_if_same_placement(self):
        track = dict(absolute_path="speech.wav", source_size=50, source_mtime_ns=222,
                     offset_seconds=0, trim_start_seconds=0, trim_end_seconds=0)
        data = {"timeline": {"duration_seconds": 18}, "tracks": [track]}
        identity = timeline_id(data)
        track["gain_db"] = -3
        self.assertEqual(identity, timeline_id(data))
        track["offset_seconds"] = 0.7
        self.assertNotEqual(identity, timeline_id(data))

    def test_explicit_folder_versus_latest_render(self):
        try:
            import webview
        except ModuleNotFoundError:
            self.skipTest("Requiere el extra app")
        from daw_podcast_automation.gui import AppBridge
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            nested = folder / "render-001"
            nested.mkdir()
            project = dict(schema_version=2, project_type="audio_folder_review_project", tracks=[],
                           timeline={"duration_seconds": 90}, profile={"name": "podcast-stereo"})
            (folder / "audio_project.json").write_text(json.dumps(project))
            (folder / "review_markers.json").write_text('{"markers":[]}')
            for root, length in ((folder, 90), (nested, 85)):
                report = dict(profile=project["profile"], qc={"duration_seconds": length},
                              final_measurement={"integrated_lufs": -16, "true_peak_dbtp": -1.2})
                (root / "render_report.json").write_text(json.dumps(report))
            api = AppBridge()
            self.assertEqual(api.read_review(str(folder), False)["duration"], 90)
            self.assertEqual(api.read_review(str(nested), False)["duration"], 85)


class LogicReadOnlyTest(unittest.TestCase):
    def test_find_tracks_behind_mixer_without_changing_focus(self):
        mixer = {"Role": "AXWindow", "Title": "Mixer"}
        tracks = {"Role": "AXWindow", "Title": "Episode - Tracks"}
        app = {"FocusedWindow": mixer, "Windows": [mixer, tracks]}
        self.assertIs(project_window(app, dict.get), tracks)
        self.assertIs(project_window({"Children": [tracks]}, dict.get), tracks)
        with self.assertRaisesRegex(ValueError, "varias ventanas"):
            project_window({"Windows": [tracks, dict(tracks, Title="Other - Pistas")]}, dict.get)
        with self.assertRaisesRegex(ValueError, "no expone ventanas"):
            project_window({}, dict.get)

    def test_matches_document_and_distinguishes_missing_from_off(self):
        window = {"Role": "AXWindow", "Document": "file:///test/A%20B.logicx/", "Children": [
            {"Role": "AXGroup", "Description": "Inspector", "Children": [
                {"Role": "AXRow", "Children": [{"Role": "AXCheckBox", "Title": "M", "Value": 1}]}]},
            {"Role": "AXGroup", "Description": "Track header", "Title": "Invitado", "Children": [
                {"Role": "AXCheckBox", "Description": "Mute", "Value": 1},
                {"Role": "AXButton", "Description": "Solo", "Value": 0}]},
            {"Role": "AXRow", "Description": "Pista", "Children": [
                {"Role": "AXTextField", "Value": "Música"},
                {"Role": "AXCheckBox", "Title": "Silenciar", "Value": 2}]}]}
        result = inspect_window(window, dict.get, Path("/test/A B.logicx"))
        self.assertTrue(result["matched"])
        self.assertEqual(result["tracks"], [{"name": "Invitado", "mute": True, "solo": False},
                                            {"name": "Música", "mute": None, "solo": None}])
        with self.assertRaisesRegex(ValueError, "no corresponde"):
            inspect_window(window, dict.get, Path("/test/A.logicx"))
        self.assertTrue(read_headers(window, dict.get, limit=1)[1])

    def test_never_assumes_matching_project_by_title(self):
        window = {"Role": "AXWindow", "Title": "Voz"}
        result = inspect_window(window, dict.get, Path("/test/Voz.logicx"))
        self.assertFalse(result["matched"])
        self.assertFalse(result["tracks"])
        with self.assertRaisesRegex(ValueError, "Abre el proyecto"):
            inspect_window(None, dict.get)

    def test_collapsed_stack_is_not_a_complete_track_listing(self):
        arrow = {"Role": "AXDisclosureTriangle", "Value": 0}
        header = {"Role": "AXLayoutItem", "Description": "Track 1", "Children": [
            arrow, {"Role": "AXCheckBox", "Description": "Mute", "Value": 0}]}
        self.assertTrue(read_headers(header, dict.get)[1])
        arrow["Value"] = 1
        self.assertFalse(read_headers(header, dict.get)[1])
