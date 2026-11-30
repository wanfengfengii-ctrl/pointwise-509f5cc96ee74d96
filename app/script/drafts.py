from dataclasses import dataclass
import sqlite3

from app.core import Conflict, NotFound


@dataclass(frozen=True)
class DraftHead:
    draft_id: str
    revision_id: int | None


class DraftExists(Conflict):
    code = 'draft_exists'


class StaleParent(Conflict):
    code = 'stale_parent'


def init_draft_store(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS drafts (
            draft_id TEXT PRIMARY KEY NOT NULL,
            revision_id INTEGER REFERENCES revisions(revision_id)
        )
    ''')


def create_draft(db: sqlite3.Connection, draft_id: str) -> DraftHead:
    cursor = db.execute('''
        INSERT INTO drafts (draft_id, revision_id) VALUES (?, NULL)
        ON CONFLICT (draft_id) DO NOTHING
    ''', (draft_id,))
    if cursor.rowcount != 1:
        raise DraftExists(f'Draft {draft_id} already exists')
    return DraftHead(draft_id, None)


def get_draft_head(db: sqlite3.Connection, draft_id: str) -> DraftHead:
    row = db.execute('SELECT draft_id, revision_id FROM drafts WHERE draft_id = ?', (draft_id,)).fetchone()
    if row is None:
        raise NotFound(f'Unknown draft {draft_id}')
    return DraftHead(*row)


def advance_draft_head(db: sqlite3.Connection, draft_id: str, parent: int | None, revision_id: int):
    cursor = db.execute('''
        UPDATE drafts SET revision_id = ?
        WHERE draft_id = ? AND revision_id IS ?
    ''', (revision_id, draft_id, parent))
    if cursor.rowcount != 1:
        raise StaleParent(f'Expected parent {parent} is no longer the head of {draft_id}')
