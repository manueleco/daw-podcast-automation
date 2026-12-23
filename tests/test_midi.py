import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import mido

from daw_podcast_automation.logic import LogicAutomationError
from daw_podcast_automation.logic_midi import LogicMidi, create_midi_song, song_interval
from daw_podcast_automation.midi_clip import extract_clip


def performance(path):
    song = mido.MidiFile(ticks_per_beat=480)
    song.add_track().append(mido.MetaMessage("set_tempo", tempo=1_000_000, time=480))
    for label in ("Piano", "Layer"):
        track = song.add_track(label)
        track.extend([
            mido.Message("program_change", program=30),
            mido.Message("sysex", data=(1, 2)),
            mido.Message("note_on", note=55, velocity=70),
            mido.Message("note_on", note=60, velocity=80, time=120),
            mido.Message("control_change", control=64, value=127, time=120),
            mido.Message("note_on", note=55, velocity=0, time=240),
            mido.Message("note_on", note=60, velocity=100, time=240),
            mido.Message("note_off", note=60, time=120),
            mido.Message("note_on", note=65, velocity=90, time=120),
        ])
    song.save(path)


class MidiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "source.mid"
        self.clip = self.root / "clip.mid"
        performance(self.source)

    def test_tempo_change_offset_pedal_and_overlapping_notes(self):
        report = extract_clip(self.source, self.clip, 0, 1, offset=.5, bpm=60)
        item, = report["tracks"]
        self.assertEqual(item["duplicates"], ["Layer"])
        self.assertEqual(item["notes"], 2)
        result = mido.MidiFile(self.clip)
        self.assertAlmostEqual(result.length, 1)
        _, track = result.tracks
        tick, events = 0, []
        for msg in track:
            tick += msg.time
            if not msg.is_meta:
                events.append((tick, msg.type, getattr(msg, "note", None),
                               getattr(msg, "velocity", None), getattr(msg, "value", None)))
        self.assertEqual(events, [
            (0, "control_change", None, None, 127),
            (0, "note_on", 60, 80, None),
            (480, "note_on", 60, 100, None),
            (720, "note_off", 60, 64, None),
            (960, "note_off", 60, 0, None),
            (960, "control_change", None, None, 0),
        ])

    def test_empty_invalid_and_existing_output(self):
        for start, end in ((-1, 2), (0, 0), (0, float("nan")), (0, 901)):
            with self.assertRaises(ValueError):
                extract_clip(self.source, self.clip, start, end)
        empty = mido.MidiFile()
        empty.add_track()
        empty.save(self.source)
        with self.assertRaisesRegex(ValueError, "No hay notas"):
            extract_clip(self.source, self.clip, 0, 2)
        self.assertFalse(self.clip.exists())
        performance(self.source)
        self.clip.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            extract_clip(self.source, self.clip, 0, 1)
        self.assertEqual(self.clip.read_bytes(), b"existing")

    @patch("daw_podcast_automation.logic_midi._tempo", return_value=120)
    @patch("daw_podcast_automation.logic_midi.LogicMidi")
    def test_only_copies_opened_and_no_success_on_failed_mute(self, adapter, _tempo):
        source, song = self.root / "Long.logicx", self.root / "Song.logicx"
        for path in (source, song):
            path.mkdir()
            (path / "ProjectData").write_bytes(b"original")
        (self.root / "export.json").write_text('{"start":0,"end":3,"frames":3,"rate":1}')
        self.assertEqual(song_interval(song), {"start": 0, "end": 3})
        logic = adapter.return_value
        logic.export.side_effect = performance
        output = self.root / "out"

        def run(folder=output, destination=song):
            return create_midi_song(source, destination, folder, 0, 3, progress=Mock())

        with self.assertRaises(LogicAutomationError):
            run(source / "out")
        with self.assertRaises(LogicAutomationError):
            run(destination=source)
        adapter.assert_not_called()
        result = run()
        target = Path(result["folder"])
        self.assertEqual(result["count"], 1)
        self.assertTrue(json.loads((target / "midi.json").read_text())["muted"])
        logic.insert.assert_called_once_with(target / "Notas.mid", ["MIDI 01 Piano"], 120)
        self.assertFalse((target / "Consulta").exists())
        logic.insert.side_effect = LogicAutomationError("mute")
        with self.assertRaisesRegex(LogicAutomationError, "mute"):
            run()
        partial, = set(output.iterdir()) - {target}
        self.assertFalse((partial / "midi.json").exists())
        for call in logic.open.call_args_list:
            self.assertTrue(call.args[0].is_relative_to(output))
        for path in (source, song):
            self.assertEqual((path / "ProjectData").read_bytes(), b"original")

    def test_transport_refuses_focus_change_and_unmuted_track(self):
        logic = object.__new__(LogicMidi)
        logic.owns_focus = Mock(return_value=False)
        logic.q = Mock()
        with self.assertRaisesRegex(LogicAutomationError, "foco"):
            logic._key(object(), 36)
        logic.q.CGEventPost.assert_not_called()
        region = {"Help": "MIDI region. starts at 1 bar  and ends", "Description": "Keys"}
        logic.get = lambda obj, attr: obj[attr]
        logic.tracks = lambda: [(None, []), (None, [region])]
        before = [("Audio", 0, 0)]
        logic.audio_state = lambda: before + [("Keys", 0, 0)]
        with self.assertRaisesRegex(LogicAutomationError, "mute"):
            logic.verify(before, ["Keys"])
        logic.audio_state = lambda: before + [("Keys", 1, 0)]
        logic.verify(before, ["Keys"])
        with self.assertRaisesRegex(LogicAutomationError, "distribución"):
            logic.verify([("Audio", 1, 0)], ["Keys"])
