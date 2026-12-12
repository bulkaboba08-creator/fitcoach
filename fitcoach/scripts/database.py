"""One private SQLite file per mode, shared between invocations."""

import json
import os
import sqlite3
from pathlib import Path
from datetime import datetime


def connect(root, mode):
    if mode not in ("personal", "test"):
        raise ValueError("Неизвестный профиль")
    os.umask(0o077)
    directory = root.parent / ".fitcoach-data"
    directory.mkdir(exist_ok=True, mode=0o700)
    db = sqlite3.connect(directory / (mode + ".sqlite3"), timeout=10)
    db.execute(
        "CREATE TABLE IF NOT EXISTS records(kind TEXT, day TEXT, payload TEXT, PRIMARY KEY(kind,day))"
    )
    return db


def put(db, kind, day, value):
    data = json.dumps(value, ensure_ascii=False, allow_nan=False)
    db.execute("INSERT OR REPLACE INTO records VALUES (?,?,?)", (kind, day, data))


def get(db, kind, day=""):
    row = db.execute(
        "SELECT payload FROM records WHERE kind=? AND day=?", (kind, day)
    ).fetchone()
    return json.loads(row[0]) if row else {}


def rows(db, kind, since="", until="9999"):
    result = db.execute(
        "SELECT day,payload FROM records WHERE kind=? AND day BETWEEN ? AND ? ORDER BY day",
        (kind, since, until),
    )
    return {day: json.loads(data) for day, data in result}


def latest(db, kind):
    row = db.execute(
        "SELECT payload FROM records WHERE kind=? ORDER BY day DESC LIMIT 1", (kind,)
    ).fetchone()
    return json.loads(row[0]) if row else None


def append(db, kind, data):
    put(db, kind, datetime.now().isoformat(timespec="microseconds"), data)
