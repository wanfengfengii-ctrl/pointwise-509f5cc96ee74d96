import sqlite3

from app.core import transaction
from app.guide.playlist import InvalidCoverage, build_playlist
from app.guide.snapshots import ReleaseSnapshot, save_snapshot
from app.guide.timing import build_chapter_timeline
from app.review.coverage import list_adopted_spans
from app.script.freeze import get_frozen_script


def release_guide(db: sqlite3.Connection, frozen_id: int, chapter_ids: list[str], adoption_ids: list[int]) -> ReleaseSnapshot:
    with transaction(db):
        frozen = get_frozen_script(db, frozen_id)
        available = {span.decision_id: span for span in list_adopted_spans(db, frozen_id)}
        if len(set(adoption_ids)) != len(adoption_ids):
            raise InvalidCoverage('List each adoption only once')
        selected = []
        for adoption_id in adoption_ids:
            if adoption_id not in available:
                raise InvalidCoverage(f'Adoption {adoption_id} is unavailable for frozen script {frozen_id}')
            selected.append(available[adoption_id])
        playlists = build_playlist(db, frozen, chapter_ids, tuple(selected))
        chapters = tuple(build_chapter_timeline(playlist) for playlist in playlists)
        return save_snapshot(db, frozen_id, frozen.revision_id, frozen.draft_id, chapters)
