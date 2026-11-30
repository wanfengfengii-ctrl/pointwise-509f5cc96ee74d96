from dataclasses import asdict, dataclass
import json
import sqlite3

from app.brief.selection import BriefSelection
from app.core import NotFound
from app.script.structure import SentenceOccurrence


@dataclass(frozen=True)
class RecordingBrief:
    brief_id: int
    frozen_id: int
    selection: BriefSelection
    cancelled: bool


def init_brief_store(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS briefs (
            brief_id INTEGER PRIMARY KEY,
            frozen_id INTEGER NOT NULL REFERENCES frozen_scripts(frozen_id),
            selection TEXT NOT NULL,
            cancelled INTEGER NOT NULL DEFAULT 0 CHECK (cancelled IN (0, 1))
        )
    ''')


def save_brief(db: sqlite3.Connection, frozen_id: int, selection: BriefSelection) -> RecordingBrief:
    cursor = db.execute('INSERT INTO briefs (frozen_id, selection) VALUES (?, ?)', (frozen_id, json.dumps(asdict(selection))))
    return RecordingBrief(cursor.lastrowid, frozen_id, selection, False)


def get_brief(db: sqlite3.Connection, brief_id: int) -> RecordingBrief:
    row = db.execute('SELECT frozen_id, selection, cancelled FROM briefs WHERE brief_id = ?', (brief_id,)).fetchone()
    if row is None:
        raise NotFound(f'Unknown brief {brief_id}')
    frozen_id, encoded_selection, cancelled = row
    selection = json.loads(encoded_selection)
    selection['sentences'] = tuple(SentenceOccurrence(**sentence) for sentence in selection['sentences'])
    return RecordingBrief(brief_id, frozen_id, BriefSelection(**selection), bool(cancelled))


def mark_cancelled(db: sqlite3.Connection, brief_id: int) -> RecordingBrief:
    db.execute('UPDATE briefs SET cancelled = 1 WHERE brief_id = ? AND cancelled = 0', (brief_id,))
    return get_brief(db, brief_id)
