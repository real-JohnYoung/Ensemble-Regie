"""Compact, transactional room archives. Keep legacy JSON files readable in place."""

import json
import os
import sqlite3
import tempfile
import zlib
from contextlib import closing


def encode(data):
    return zlib.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), 3)


def decode(blob):
    return json.loads(zlib.decompress(blob))


def load(path, verify):
    if path.suffix == ".json":
        data = json.loads(path.read_text())
        verify(data)
        return data
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        data = decode(db.execute("SELECT body FROM meta WHERE id=1").fetchone()[0])
        verify(data)
        data["log"] = [
            decode(row[0]) for row in db.execute("SELECT body FROM messages ORDER BY id")
        ]
        return data


def save(path, data, create=False, append=False, compact=False, updates=()):
    if path.suffix == ".json":
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as f:
            try:
                json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
                f.flush()
                os.fsync(f.fileno())
                os.replace(f.name, path)
            finally:
                from pathlib import Path

                Path(f.name).unlink(missing_ok=True)
        return
    if create:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA secure_delete=ON")
            if create:
                db.execute("PRAGMA page_size=1024")
                db.execute("PRAGMA auto_vacuum=FULL")
                db.execute("CREATE TABLE meta (id INTEGER PRIMARY KEY, body BLOB NOT NULL)")
                db.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, body BLOB NOT NULL)")
            with db:
                if not append and not updates:
                    db.execute(
                        "REPLACE INTO meta VALUES (1,?)",
                        (encode({k: v for k, v in data.items() if k != "log"}),),
                    )
                if updates:
                    db.executemany(
                        "UPDATE messages SET body=? WHERE id=?",
                        ((encode(data["log"][i - 1]), i) for i in updates),
                    )
                if compact:
                    db.execute("DELETE FROM messages")
                if compact or append:
                    rows = data["log"] if compact else data["log"][-1:]
                    db.executemany(
                        "INSERT INTO messages VALUES (?,?)", ((m["id"], encode(m)) for m in rows)
                    )
    except Exception:
        if create:
            path.unlink(missing_ok=True)
        raise
