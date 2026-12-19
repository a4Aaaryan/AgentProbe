"""Complete records in SQLite and a recoverable JSONL export."""

import sqlite3
import os
import tempfile
import time
from pathlib import Path

from agentprobe.contracts import RunRecord


class RunStore:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.directory / "index.sqlite")
        self.connection.execute("CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, body TEXT NOT NULL)")

    def save(self, run: RunRecord):
        body = run.model_dump_json()
        # SQLite is the source of truth; regenerate JSONL atomically after commit.
        with self.connection:
            self.connection.execute("INSERT INTO runs VALUES (?, ?, ?) ON CONFLICT(run_id) DO UPDATE SET body=excluded.body",
                                    (run.run_id, run.case_id, body))
        self.export_jsonl()

    def export_jsonl(self):
        target = self.directory / "runs.jsonl"
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                             dir=self.directory, prefix=".runs-", suffix=".tmp",
                                             delete=False) as output:
                temporary = Path(output.name)
                for row in self.connection.execute("SELECT body FROM runs ORDER BY run_id"):
                    output.write(row[0] + "\n")
                output.flush()
                os.fsync(output.fileno())
            for attempt in range(5):
                try:
                    os.replace(temporary, target)
                    break
                except PermissionError:
                    # Windows indexers/sync clients can briefly hold the target open.
                    if attempt == 4:
                        raise
                    time.sleep(.02 * 2 ** attempt)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def load(self, run_id):
        row = self.connection.execute("SELECT body FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(run_id)
        return RunRecord.model_validate_json(row[0])

    def close(self):
        self.connection.close()
