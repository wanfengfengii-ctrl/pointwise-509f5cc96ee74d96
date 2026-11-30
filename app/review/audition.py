from dataclasses import dataclass
import sqlite3

from app.core import InvalidInput, NotFound
from app.intake.originals import has_original
from app.intake.receipts import RecordingReceipt


@dataclass(frozen=True)
class AuditionRecord:
    audition_id: int
    receipt_id: str
    recording_id: int
    passed: bool


def init_audition_store(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS auditions (
            audition_id INTEGER PRIMARY KEY,
            receipt_id TEXT NOT NULL REFERENCES receipts(receipt_id),
            recording_id INTEGER NOT NULL REFERENCES originals(recording_id),
            passed INTEGER NOT NULL CHECK (passed IN (0, 1))
        )
    ''')


def record_audition(db: sqlite3.Connection, receipt: RecordingReceipt, passed: bool) -> AuditionRecord:
    if type(passed) is not bool:
        raise InvalidInput('passed must be a boolean')
    if not has_original(db, receipt.recording_id):
        raise NotFound(f'Receipt {receipt.receipt_id} has no readable original')
    cursor = db.execute('''
        INSERT INTO auditions (receipt_id, recording_id, passed) VALUES (?, ?, ?)
    ''', (receipt.receipt_id, receipt.recording_id, passed))
    return AuditionRecord(cursor.lastrowid, receipt.receipt_id, receipt.recording_id, passed)


def get_audition(db: sqlite3.Connection, audition_id: int) -> AuditionRecord:
    row = db.execute('''
        SELECT receipt_id, recording_id, passed FROM auditions WHERE audition_id = ?
    ''', (audition_id,)).fetchone()
    if row is None:
        raise NotFound(f'Unknown audition {audition_id}')
    receipt_id, recording_id, passed = row
    return AuditionRecord(audition_id, receipt_id, recording_id, bool(passed))
