from dataclasses import asdict, dataclass
import json
import sqlite3

from app.core import NotFound, transaction
from app.script.drafts import StaleParent, advance_draft_head, create_draft, get_draft_head
from app.script.edits import EditBatch, apply_edits
from app.script.structure import ScriptStructure, structure_from_payload


@dataclass(frozen=True)
class ScriptRevision:
    revision_id: int
    draft_id: str
    parent_revision: int | None
    structure: ScriptStructure
    edit_facts: tuple[dict, ...]


def init_revision_store(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS revisions (
            revision_id INTEGER PRIMARY KEY,
            draft_id TEXT NOT NULL REFERENCES drafts(draft_id),
            parent_revision INTEGER REFERENCES revisions(revision_id),
            structure TEXT NOT NULL,
            edit_facts TEXT NOT NULL
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS revisions_draft ON revisions(draft_id, revision_id)')


def commit_revision(db: sqlite3.Connection, draft_id: str, parent: int | None, batch: EditBatch) -> ScriptRevision:
    with transaction(db):
        if parent is None:
            create_draft(db, draft_id)
            base = ScriptStructure(())
        else:
            head = get_draft_head(db, draft_id)
            if head.revision_id != parent:
                raise StaleParent(f'Expected parent {parent}, current head is {head.revision_id}')
            base = get_revision(db, parent).structure

        # Allocate inside the writer transaction so new occurrences can use this revision as their namespace.
        revision_id = db.execute('SELECT COALESCE(MAX(revision_id), 0) + 1 FROM revisions').fetchone()[0]
        structure, facts = apply_edits(base, batch, revision_id)
        db.execute('''
            INSERT INTO revisions (revision_id, draft_id, parent_revision, structure, edit_facts)
            VALUES (?, ?, ?, ?, ?)
        ''', (revision_id, draft_id, parent, json.dumps(asdict(structure)), json.dumps(facts)))
        advance_draft_head(db, draft_id, parent, revision_id)
        return ScriptRevision(revision_id, draft_id, parent, structure, facts)


def get_revision(db: sqlite3.Connection, revision_id: int) -> ScriptRevision:
    row = db.execute('''
        SELECT draft_id, parent_revision, structure, edit_facts FROM revisions WHERE revision_id = ?
    ''', (revision_id,)).fetchone()
    if row is None:
        raise NotFound(f'Unknown revision {revision_id}')
    draft_id, parent, structure, facts = row
    return ScriptRevision(revision_id, draft_id, parent, structure_from_payload(json.loads(structure)), tuple(json.loads(facts)))
