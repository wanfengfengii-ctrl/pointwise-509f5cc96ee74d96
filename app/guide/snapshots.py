from dataclasses import asdict, dataclass
import json
import sqlite3

from app.guide.timing import ChapterTimeline, TimedClip


@dataclass(frozen=True)
class ReleaseSnapshot:
    release_id: int
    frozen_id: int
    revision_id: int
    draft_id: str
    chapters: tuple[ChapterTimeline, ...]


def init_release_store(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS releases (
            release_id INTEGER PRIMARY KEY,
            frozen_id INTEGER NOT NULL REFERENCES frozen_scripts(frozen_id),
            revision_id INTEGER NOT NULL REFERENCES revisions(revision_id),
            draft_id TEXT NOT NULL REFERENCES drafts(draft_id),
            chapters TEXT NOT NULL
        )
    ''')


def save_snapshot(db: sqlite3.Connection, frozen_id: int, revision_id: int, draft_id: str, chapters: tuple[ChapterTimeline, ...]) -> ReleaseSnapshot:
    payload = json.dumps([asdict(chapter) for chapter in chapters])
    cursor = db.execute('''
        INSERT INTO releases (frozen_id, revision_id, draft_id, chapters) VALUES (?, ?, ?, ?)
    ''', (frozen_id, revision_id, draft_id, payload))
    return ReleaseSnapshot(cursor.lastrowid, frozen_id, revision_id, draft_id, chapters)


def load_snapshot(db: sqlite3.Connection, release_id: int) -> ReleaseSnapshot | None:
    row = db.execute('''
        SELECT frozen_id, revision_id, draft_id, chapters FROM releases WHERE release_id = ?
    ''', (release_id,)).fetchone()
    if row is None:
        return None
    frozen_id, revision_id, draft_id, payload = row
    timelines = []
    for chapter in json.loads(payload):
        chapter['clips'] = tuple(TimedClip(**clip) for clip in chapter['clips'])
        timelines.append(ChapterTimeline(**chapter))
    return ReleaseSnapshot(release_id, frozen_id, revision_id, draft_id, tuple(timelines))
