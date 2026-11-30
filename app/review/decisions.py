from dataclasses import dataclass
import sqlite3

from app.brief.register import get_brief
from app.core import NotFound, transaction
from app.intake.receipts import get_receipt
from app.review.audition import record_audition
from app.review.coverage import AdoptedSpan, save_adopted_span
from app.review.eligibility import assess_eligibility
from app.script.freeze import get_frozen_script


@dataclass(frozen=True)
class AdoptionDecision:
    decision_id: int
    audition_id: int
    receipt_id: str
    frozen_id: int
    status: str
    reason: str | None
    coverage: AdoptedSpan | None


def init_decision_store(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS decisions (
            decision_id INTEGER PRIMARY KEY,
            audition_id INTEGER NOT NULL UNIQUE REFERENCES auditions(audition_id),
            receipt_id TEXT NOT NULL REFERENCES receipts(receipt_id),
            frozen_id INTEGER NOT NULL REFERENCES frozen_scripts(frozen_id),
            status TEXT NOT NULL CHECK (status IN ('adopted', 'rejected')),
            reason TEXT,
            CHECK ((status = 'adopted' AND reason IS NULL) OR (status = 'rejected' AND reason IS NOT NULL))
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS decisions_receipt ON decisions(receipt_id, decision_id)')


def adopt_receipt(db: sqlite3.Connection, receipt_id: str, frozen_id: int, passed: bool) -> AdoptionDecision:
    with transaction(db):
        receipt = get_receipt(db, receipt_id)
        target = get_frozen_script(db, frozen_id)
        brief = get_brief(db, receipt.brief_id)
        audition = record_audition(db, receipt, passed)
        result = assess_eligibility(brief, target, audition)
        status = 'adopted' if result.adopted else 'rejected'
        cursor = db.execute('''
            INSERT INTO decisions (audition_id, receipt_id, frozen_id, status, reason) VALUES (?, ?, ?, ?, ?)
        ''', (audition.audition_id, receipt_id, frozen_id, status, result.reason))
        decision_id = cursor.lastrowid
        coverage = None
        if result.adopted:
            coverage = save_adopted_span(db, decision_id, receipt_id, frozen_id, result)
        return AdoptionDecision(decision_id, audition.audition_id, receipt_id, frozen_id, status, result.reason, coverage)


_DECISION_ROWS = '''
    SELECT d.decision_id, d.audition_id, d.receipt_id, d.frozen_id, d.status, d.reason,
           s.chapter_id, s.start, s.end
    FROM decisions d LEFT JOIN adopted_spans s ON s.decision_id = d.decision_id
'''


def _decision_from_row(row) -> AdoptionDecision:
    decision_id, audition_id, receipt_id, frozen_id, status, reason, chapter_id, start, end = row
    coverage = None
    if chapter_id is not None:
        coverage = AdoptedSpan(decision_id, receipt_id, frozen_id, chapter_id, start, end)
    return AdoptionDecision(decision_id, audition_id, receipt_id, frozen_id, status, reason, coverage)


def find_decision(db: sqlite3.Connection, decision_id: int) -> AdoptionDecision | None:
    row = db.execute(_DECISION_ROWS + ' WHERE d.decision_id = ?', (decision_id,)).fetchone()
    return _decision_from_row(row) if row is not None else None


def get_decision(db: sqlite3.Connection, decision_id: int) -> AdoptionDecision:
    decision = find_decision(db, decision_id)
    if decision is None:
        raise NotFound(f'Unknown decision {decision_id}')
    return decision


def list_receipt_decisions(db: sqlite3.Connection, receipt_id: str) -> tuple[AdoptionDecision, ...]:
    rows = db.execute(_DECISION_ROWS + ' WHERE d.receipt_id = ? ORDER BY d.decision_id', (receipt_id,))
    return tuple(_decision_from_row(row) for row in rows)
