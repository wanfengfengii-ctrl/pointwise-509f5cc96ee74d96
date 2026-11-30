from dataclasses import dataclass
import sqlite3

from app.core import NotFound


@dataclass(frozen=True)
class OriginalRecording:
    recording_id: int
    data: bytes


def init_original_store(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS originals (
            recording_id INTEGER PRIMARY KEY,
            data BLOB NOT NULL CHECK (typeof(data) = 'blob' AND length(data) > 0)
        )
    ''')


def save_original(db: sqlite3.Connection, data: bytes) -> OriginalRecording:
    cursor = db.execute('INSERT INTO originals (data) VALUES (?)', (data,))
    return OriginalRecording(cursor.lastrowid, data)


def get_original(db: sqlite3.Connection, recording_id: int) -> OriginalRecording:
    row = db.execute('SELECT data FROM originals WHERE recording_id = ?', (recording_id,)).fetchone()
    if row is None:
        raise NotFound(f'Unknown original recording {recording_id}')
    return OriginalRecording(recording_id, row[0])


def matches_original_bytes(db: sqlite3.Connection, recording_id: int, data: bytes) -> bool:
    return get_original(db, recording_id).data == data


def has_original(db: sqlite3.Connection, recording_id: int) -> bool:
    row = db.execute('SELECT 1 FROM originals WHERE recording_id = ? AND length(data) > 0', (recording_id,)).fetchone()
    return row is not None
