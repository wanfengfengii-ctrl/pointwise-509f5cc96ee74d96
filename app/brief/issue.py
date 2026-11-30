import sqlite3

from app.brief.register import RecordingBrief, save_brief
from app.brief.selection import select_range
from app.core import transaction
from app.script.freeze import get_frozen_script


def issue_brief(db: sqlite3.Connection, frozen_id: int, start: dict, end: dict) -> RecordingBrief:
    with transaction(db):
        frozen = get_frozen_script(db, frozen_id)
        selection = select_range(frozen, start, end)
        return save_brief(db, frozen_id, selection)
