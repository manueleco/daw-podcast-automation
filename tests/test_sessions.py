import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from daw_podcast_automation.sessions import SessionLibrary


class SessionLibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.store = SessionLibrary(self.directory)
        self.state = {"schema": 1, "summary": "4 pistas", "cursor": 42.6, "cuts": [[5, 15]],
                      "fields": {"video-master": True}, "comparison": ["first", "second"]}

    def test_round_trip_history_and_independent_copy(self):
        a = self.store.save("Primero", "Corte", self.state)
        self.state["cursor"] = 60
        self.store.save("Revisado", "Música", self.state, a["session"], 1)
        b = self.store.save("Copia", "", self.state)
        reopened = SessionLibrary(self.directory)
        self.assertEqual(len(reopened.entries()), 2)
        self.assertEqual([x["revision"] for x in reopened.entries(a["session"])], [2, 1])
        self.assertEqual(reopened.read(a["session"], 1)["workspace"]["cursor"], 42.6)
        self.assertEqual(reopened.read(a["session"], 2)["notes"], "Música")
        self.assertEqual(reopened.read(b["session"], 1)["workspace"], self.state)
        self.assertNotIn("workspace", reopened.entries()[0])

    def test_stale_save_and_missing_version(self):
        a = self.store.save("Prueba", "", self.state)
        self.store.save("Prueba", "", self.state, a["session"], 1)
        with self.assertRaises(ValueError):
            self.store.save("Anterior", "", self.state, a["session"], 1)
        with self.assertRaises(ValueError):
            self.store.read(a["session"], 3)
        self.assertEqual(self.store.entries()[0]["revision"], 2)

    def test_invalid_data_does_not_create_snapshot(self):
        for name, state in [(" ", self.state), ("X", {}), ("X", dict(self.state, cursor=float("nan")))]:
            with self.assertRaises(ValueError):
                self.store.save(name, "", state)
        self.assertEqual(self.store.entries(), [])

    def test_storage_is_local_and_names_are_not_filenames(self):
        with patch.object(Path, "home", return_value=self.directory):
            library = SessionLibrary()
            library.save("../outside", "", self.state)
            self.assertTrue(library.directory.is_relative_to(self.directory / "Library/Application Support"))
            self.assertFalse((library.directory.parent / "outside").exists())
            self.assertEqual((library.directory / "library.sqlite3").stat().st_mode & 0o077, 0)
