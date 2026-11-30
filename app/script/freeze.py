from dataclasses import dataclass
import sqlite3

from app.core import NotFound, Unprocessable, transaction
from app.script.revisions import get_revision
from app.script.structure import ScriptStructure


@dataclass(frozen=True)
class FrozenScript:
    frozen_id: int
    draft_id: str
    revision_id: int
    structure: ScriptStructure


class WrongDraftRevision(Unprocessable):
    code = 'wrong_draft_revision'


def init_frozen_store(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS frozen_scripts (
            frozen_id INTEGER PRIMARY KEY,
            revision_id INTEGER NOT NULL REFERENCES revisions(revision_id)
        )
    ''')


def freeze_script(db: sqlite3.Connection, draft_id: str, revision_id: int) -> FrozenScript:
    with transaction(db):
        revision = get_revision(db, revision_id)
        if revision.draft_id != draft_id:
            raise WrongDraftRevision(f'Revision {revision_id} belongs to a different draft')
        cursor = db.execute('INSERT INTO frozen_scripts (revision_id) VALUES (?)', (revision_id,))
        return FrozenScript(cursor.lastrowid, draft_id, revision_id, revision.structure)


def get_frozen_script(db: sqlite3.Connection, frozen_id: int) -> FrozenScript:
    row = db.execute('SELECT revision_id FROM frozen_scripts WHERE frozen_id = ?', (frozen_id,)).fetchone()
    if row is None:
        raise NotFound(f'Unknown frozen script {frozen_id}')
    revision = get_revision(db, row[0])
    return FrozenScript(frozen_id, revision.draft_id, revision.revision_id, revision.structure)
