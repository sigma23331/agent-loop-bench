"""Transactions joining merge progress, output bytes, and source retention."""
from core import LIMIT, RequestError


class MergeStore:
    def __init__(self, db):
        self.db = db
        db.executescript("""
            CREATE TABLE IF NOT EXISTS uploads (
                id TEXT PRIMARY KEY, data BLOB NOT NULL, size INTEGER, metadata TEXT, concat TEXT);
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, state TEXT NOT NULL, expected TEXT, error TEXT);
            CREATE TABLE IF NOT EXISTS sources (
                job TEXT NOT NULL, position INTEGER NOT NULL, source TEXT NOT NULL,
                PRIMARY KEY (job, position));
            CREATE INDEX IF NOT EXISTS source_dependents ON sources (source);
        """)

    def job(self, identity):
        row = self.db.execute("SELECT state, expected, error FROM jobs WHERE id=?", (identity,)).fetchone()
        if row is None:
            return None
        return dict(zip(("state", "expected", "error"), row))

    def create(self, identity, concat, metadata, sources, expected):
        with self.db:
            self.db.execute("INSERT INTO uploads VALUES (?, ?, NULL, ?, ?)",
                            (identity, b"", metadata, concat))
            self.db.execute("INSERT INTO jobs VALUES (?, 'waiting', ?, NULL)", (identity, expected))
            self.db.executemany("INSERT INTO sources VALUES (?, ?, ?)",
                                [(identity, index, source) for index, source in enumerate(sources)])

    def delete(self, identity):
        pinned = self.db.execute("""
            SELECT 1 FROM sources JOIN jobs ON sources.job=jobs.id
            WHERE sources.source=? AND jobs.state IN ('waiting', 'copying') LIMIT 1
        """, (identity,)).fetchone()
        if pinned:
            raise RequestError(409)
        with self.db:
            self.db.execute("DELETE FROM sources WHERE job=?", (identity,))
            self.db.execute("DELETE FROM jobs WHERE id=?", (identity,))
            self.db.execute("DELETE FROM uploads WHERE id=?", (identity,))

    def advance(self, identity, offset, budget, digest):
        job = self.job(identity)
        if job is None:
            raise RequestError(400)
        data, size = self.db.execute("SELECT data, size FROM uploads WHERE id=?", (identity,)).fetchone()
        if offset != len(data) or job["state"] == "failed":
            raise RequestError(409)
        if job["state"] == "complete":
            return "complete", offset
        parts = self.db.execute("""
            SELECT uploads.data, uploads.size FROM sources
            JOIN uploads ON sources.source=uploads.id
            WHERE sources.job=? ORDER BY sources.position
        """, (identity,)).fetchall()
        if any(length is None or len(part) != length for part, length in parts):
            raise RequestError(409)
        total = sum(length for _, length in parts)
        if total > LIMIT:
            with self.db:
                self.db.execute("UPDATE jobs SET state='failed', error='size' WHERE id=?", (identity,))
            return "failed", 0
        # Traverse logical occurrences, preserving repeats and skipping zero-length parts.
        remaining = budget
        skip = offset
        chunks = []
        for part, length in parts:
            if skip >= length:
                skip -= length
                continue
            count = min(remaining, length - skip)
            chunks.append(part[skip:skip + count])
            remaining -= count
            skip = 0
            if remaining == 0:
                break
        updated = data + b"".join(chunks)
        state = "copying"
        error = None
        if len(updated) == total:
            state = "complete"
            if job["expected"] is not None and digest(updated) != job["expected"]:
                state, error = "failed", "checksum"
        with self.db:
            self.db.execute("UPDATE uploads SET data=?, size=? WHERE id=?", (updated, total, identity))
            self.db.execute("UPDATE jobs SET state=?, error=? WHERE id=?", (state, error, identity))
        return state, len(updated)
