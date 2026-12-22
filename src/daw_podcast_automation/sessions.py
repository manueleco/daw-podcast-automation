"""Local workspace snapshots. Audio and project files stay in place."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


class SessionLibrary:
    def __init__(self, directory: Path | None = None):
        self.directory = directory or Path.home() / "Library/Application Support/Logic Podcast Automation/Sessions"

    @contextmanager
    def _connect(self):
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self.directory / "library.sqlite3"
        if not path.exists():
            path.touch(mode=0o600, exist_ok=True)
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("""
                    CREATE TABLE IF NOT EXISTS snapshots (
                        session TEXT NOT NULL, revision INTEGER NOT NULL,
                        saved TEXT NOT NULL, title TEXT NOT NULL, notes TEXT NOT NULL,
                        summary TEXT NOT NULL, workspace TEXT NOT NULL,
                        PRIMARY KEY (session, revision)
                    )
                """)
                yield db
        finally:
            db.close()

    def save(self, title: str, notes: str, workspace: dict, session: str = "", base: int = 0) -> dict:
        title = title.strip()
        if not title or len(title) > 140 or len(notes) > 4000:
            raise ValueError("Revisa el nombre y las notas de la sesión.")
        if not isinstance(workspace, dict) or workspace.get("schema") != 1:
            raise ValueError("Formato de sesión incompatible.")
        encoded = json.dumps(workspace, allow_nan=False, ensure_ascii=False)
        if len(encoded) > 4_000_000:
            raise ValueError("Esta sesión es demasiado grande para guardar.")
        summary = str(workspace.get("summary", ""))[:400]
        saved = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if session:
                latest = db.execute("SELECT max(revision) FROM snapshots WHERE session=?", (session,)).fetchone()[0]
                if not latest or latest != base:
                    raise ValueError("La sesión cambió en otra ventana. Guarda una copia o vuelve a abrirla.")
            else:
                session, base = uuid4().hex, 0
            db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?)",
                       (session, base + 1, saved, title, notes.strip(), summary, encoded))
        return {"session": session, "revision": base + 1, "saved": saved, "title": title}

    def entries(self, session: str = "") -> list[dict]:
        with self._connect() as db:
            if session:
                rows = db.execute("""
                    SELECT session, revision, saved, title, notes, summary
                    FROM snapshots WHERE session=? ORDER BY revision DESC
                """, (session,))
            else:
                rows = db.execute("""
                    SELECT session, revision, saved, title, notes, summary FROM snapshots
                    WHERE (session, revision) IN
                      (SELECT session, max(revision) FROM snapshots GROUP BY session)
                    ORDER BY saved DESC
                """)
            return [dict(row) for row in rows]

    def read(self, session: str, revision: int) -> dict:
        with self._connect() as db:
            row = db.execute("SELECT * FROM snapshots WHERE session=? AND revision=?",
                             (session, revision)).fetchone()
            if not row:
                raise ValueError("No se encontró esa versión.")
            result = dict(row)
        result["workspace"] = json.loads(result["workspace"])
        if result["workspace"].get("schema") != 1:
            raise ValueError("Versión de sesión no compatible.")
        return result
