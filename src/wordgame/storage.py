"""All SQL lives here."""
import sqlite3
import tempfile
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

# Never edit a released entry. To change the database, append a new one.
MIGRATIONS = [
    """
    CREATE TABLE rounds (
        id           INTEGER PRIMARY KEY,
        uuid         TEXT NOT NULL UNIQUE,
        game         TEXT NOT NULL,
        prompt       TEXT NOT NULL,
        duration_s   INTEGER NOT NULL,
        input_method TEXT NOT NULL,
        started_at   TEXT NOT NULL,
        reviewed     INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE words (
        id        INTEGER PRIMARY KEY,
        round_id  INTEGER NOT NULL REFERENCES rounds(id) ON DELETE CASCADE,
        position  INTEGER NOT NULL,
        text      TEXT NOT NULL,
        offset_s  REAL NOT NULL,
        confirmed INTEGER NOT NULL DEFAULT 1,
        UNIQUE (round_id, position)
    );
    CREATE INDEX rounds_by_prompt ON rounds (game, prompt);
    """,
    """
    ALTER TABLE words ADD COLUMN counted INTEGER;
    ALTER TABLE words ADD COLUMN is_new INTEGER;
    CREATE TABLE round_stats (
        round_id       INTEGER PRIMARY KEY REFERENCES rounds(id) ON DELETE CASCADE,
        word_count     INTEGER NOT NULL,
        per_minute     REAL NOT NULL,
        average_pause  REAL,
        median_pause   REAL,
        longest_pause  REAL,
        earlier_rounds INTEGER NOT NULL,
        new_count      INTEGER NOT NULL,
        repeat_rate    REAL,
        lifetime_total INTEGER NOT NULL
    );
    CREATE VIEW progress AS
        SELECT r.id AS round_id, r.started_at, r.game, r.prompt,
               r.duration_s, r.input_method, s.word_count, s.per_minute,
               s.average_pause, s.median_pause, s.longest_pause,
               s.earlier_rounds, s.new_count, s.repeat_rate, s.lifetime_total
        FROM rounds r JOIN round_stats s ON s.round_id = r.id;
    """,
]


def check_backup(path):
    """Raise ValueError unless path is a usable backup; return round count."""
    try:
        with closing(sqlite3.connect(path)) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            healthy = db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            rounds = db.execute("SELECT COUNT(*) FROM rounds").fetchone()[0]
            db.execute("SELECT round_id, text, offset_s, confirmed FROM words LIMIT 1")
    except sqlite3.DatabaseError:
        raise ValueError("That file is not a Word Retrieval backup.") from None
    if not healthy:
        raise ValueError("That backup file is damaged.")
    if not 1 <= version <= len(MIGRATIONS):
        raise ValueError("That backup is from an unknown or newer app version.")
    return rounds


class Storage:
    def __init__(self, path):
        self.path = Path(path)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def _migrate(self):
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise RuntimeError("This database is from a newer version of the app.")
        for number, script in enumerate(MIGRATIONS[version:], version + 1):
            self.db.executescript(
                f"BEGIN; {script}; PRAGMA user_version = {number}; COMMIT;")

    def export_bytes(self):
        """A complete, consistent copy of the database."""
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "export.db"
            with closing(sqlite3.connect(target)) as copy:
                self.db.backup(copy)
            return target.read_bytes()

    def import_bytes(self, data):
        """Replace everything with a backup. Returns its number of rounds.

        The backup is checked first. The current data is kept next to the
        database as *.before-import in case the wrong file was chosen.
        """
        with tempfile.TemporaryDirectory() as folder:
            source_path = Path(folder) / "import.db"
            source_path.write_bytes(data)
            rounds = check_backup(source_path)
            safety = self.path.with_name(self.path.name + ".before-import")
            safety.write_bytes(self.export_bytes())
            with closing(sqlite3.connect(source_path)) as source:
                source.backup(self.db)
        self._migrate()  # upgrades a backup made by an older version
        return rounds

    def close(self):
        self.db.close()

    def add_round(self, game, prompt, duration_s, input_method, heard):
        """heard: [(text, offset_seconds)]. Returns the new round id."""
        now = datetime.now(timezone.utc).isoformat()
        with self.db:
            round_id = self.db.execute(
                "INSERT INTO rounds (uuid, game, prompt, duration_s,"
                " input_method, started_at) VALUES (?, ?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), game, prompt, duration_s, input_method, now),
            ).lastrowid
            self.db.executemany(
                "INSERT INTO words (round_id, position, text, offset_s)"
                " VALUES (?, ?, ?, ?)",
                [(round_id, i, text, offset)
                 for i, (text, offset) in enumerate(heard)],
            )
        return round_id

    def confirm(self, round_id, rejected_positions):
        with self.db:
            self.db.execute(
                "UPDATE words SET confirmed = 1 WHERE round_id = ?", (round_id,))
            self.db.executemany(
                "UPDATE words SET confirmed = 0 WHERE round_id = ? AND position = ?",
                [(round_id, p) for p in rejected_positions])
            self.db.execute(
                "UPDATE rounds SET reviewed = 1 WHERE id = ?", (round_id,))

    def save_stats(self, round_id, report, counted_positions, new_positions):
        columns = ("per_minute", "average_pause", "median_pause",
                   "longest_pause", "earlier_rounds", "repeat_rate",
                   "lifetime_total")
        values = [round_id, report["count"], len(report["new_words"])]
        values += [report[c] for c in columns]
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO round_stats (round_id, word_count,"
                f" new_count, {', '.join(columns)})"
                f" VALUES ({', '.join('?' * len(values))})", values)
            self.db.execute(
                "UPDATE words SET counted = 0, is_new = 0 WHERE round_id = ?",
                (round_id,))
            self.db.executemany(
                "UPDATE words SET counted = 1, is_new = ?"
                " WHERE round_id = ? AND position = ?",
                [(p in new_positions, round_id, p) for p in counted_positions])

    def round(self, round_id):
        """(game, prompt, duration_s, input_method, reviewed)"""
        row = self.db.execute(
            "SELECT game, prompt, duration_s, input_method, reviewed"
            " FROM rounds WHERE id = ?", (round_id,)).fetchone()
        if row is None:
            raise KeyError(f"No round {round_id}")
        return row

    def words(self, round_id):
        with closing(self.db.execute(
                "SELECT text, offset_s, confirmed FROM words"
                " WHERE round_id = ? ORDER BY position", (round_id,))) as rows:
            return rows.fetchall()

    def reviewed_round_ids(self, game, prompt=None, before_id=None):
        sql = "SELECT id FROM rounds WHERE reviewed = 1 AND game = ?"
        args = [game]
        if prompt is not None:
            sql += " AND prompt = ?"
            args.append(prompt)
        if before_id is not None:
            sql += " AND id < ?"
            args.append(before_id)
        return [r[0] for r in self.db.execute(sql + " ORDER BY id", args)]

    def progress_rows(self, game_key):
        """Stored metrics, one dict per reviewed round, oldest first."""
        cursor = self.db.execute(
            "SELECT * FROM progress WHERE game = ? ORDER BY round_id", (game_key,))
        names = [d[0] for d in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    def recent_prompts(self, game, limit):
        return [r[0] for r in self.db.execute(
            "SELECT prompt FROM rounds WHERE game = ? ORDER BY id DESC LIMIT ?",
            (game, limit))]
