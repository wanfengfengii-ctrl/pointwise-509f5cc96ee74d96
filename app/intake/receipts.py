from dataclasses import dataclass
import sqlite3

from app.core import NotFound
from app.intake.originals import OriginalRecording


@dataclass(frozen=True)
class RecordingReceipt:
    receipt_id: str
    brief_id: int
    recording_id: int
    duration_ms: int


def init_receipt_store(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS receipts (
            receipt_id TEXT PRIMARY KEY NOT NULL,
            brief_id INTEGER NOT NULL REFERENCES briefs(brief_id),
            recording_id INTEGER NOT NULL UNIQUE REFERENCES originals(recording_id),
            duration_ms INTEGER NOT NULL CHECK (typeof(duration_ms) = 'integer' AND duration_ms >= 0)
        )
    ''')


def save_receipt(db: sqlite3.Connection, receipt_id: str, brief_id: int, original: OriginalRecording, duration_ms: int) -> RecordingReceipt:
    db.execute('''
        INSERT INTO receipts (receipt_id, brief_id, recording_id, duration_ms) VALUES (?, ?, ?, ?)
    ''', (receipt_id, brief_id, original.recording_id, duration_ms))
    return RecordingReceipt(receipt_id, brief_id, original.recording_id, duration_ms)


def find_receipt(db: sqlite3.Connection, receipt_id: str) -> RecordingReceipt | None:
    row = db.execute('''
        SELECT brief_id, recording_id, duration_ms FROM receipts WHERE receipt_id = ?
    ''', (receipt_id,)).fetchone()
    return RecordingReceipt(receipt_id, *row) if row is not None else None


def get_receipt(db: sqlite3.Connection, receipt_id: str) -> RecordingReceipt:
    receipt = find_receipt(db, receipt_id)
    if receipt is None:
        raise NotFound(f'Unknown receipt {receipt_id}')
    return receipt
