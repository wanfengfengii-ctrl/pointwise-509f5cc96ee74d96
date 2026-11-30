from dataclasses import dataclass
import sqlite3

from app.review.eligibility import EligibilityResult


@dataclass(frozen=True)
class AdoptedSpan:
    decision_id: int
    receipt_id: str
    frozen_id: int
    chapter_id: str
    start: int
    end: int


def init_coverage_store(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS adopted_spans (
            decision_id INTEGER PRIMARY KEY REFERENCES decisions(decision_id),
            receipt_id TEXT NOT NULL REFERENCES receipts(receipt_id),
            frozen_id INTEGER NOT NULL REFERENCES frozen_scripts(frozen_id),
            chapter_id TEXT NOT NULL,
            start INTEGER NOT NULL CHECK (start >= 0),
            end INTEGER NOT NULL CHECK (end > start)
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS adopted_spans_target ON adopted_spans(frozen_id, chapter_id, start)')


def save_adopted_span(db: sqlite3.Connection, decision_id: int, receipt_id: str, frozen_id: int, result: EligibilityResult) -> AdoptedSpan:
    if not result.adopted or result.chapter_id is None or result.start is None or result.end is None:
        raise ValueError('Successful eligibility with a complete range is required')
    db.execute('''
        INSERT INTO adopted_spans (decision_id, receipt_id, frozen_id, chapter_id, start, end)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (decision_id, receipt_id, frozen_id, result.chapter_id, result.start, result.end))
    return AdoptedSpan(decision_id, receipt_id, frozen_id, result.chapter_id, result.start, result.end)


def list_adopted_spans(db: sqlite3.Connection, frozen_id: int) -> tuple[AdoptedSpan, ...]:
    rows = db.execute('''
        SELECT decision_id, receipt_id, frozen_id, chapter_id, start, end
        FROM adopted_spans WHERE frozen_id = ? ORDER BY chapter_id, start, decision_id
    ''', (frozen_id,))
    return tuple(AdoptedSpan(*row) for row in rows)
