import sqlite3

from app.core import NotFound
from app.guide.history import get_release
from app.guide.timing import ChapterTimeline
from app.listen.store import ListenJourney


def release_chapter(db: sqlite3.Connection, listen: ListenJourney) -> ChapterTimeline:
    snapshot = get_release(db, listen.release_id)
    for chapter in snapshot.chapters:
        if chapter.chapter_id == listen.chapter_id:
            return chapter
    raise NotFound(f'Release {listen.release_id} has no chapter {listen.chapter_id}')
