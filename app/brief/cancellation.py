import sqlite3

from app.brief.register import RecordingBrief, mark_cancelled
from app.core import Conflict, transaction


class BriefCancelled(Conflict):
    code = 'brief_cancelled'


def cancel_brief(db: sqlite3.Connection, brief_id: int) -> RecordingBrief:
    with transaction(db):
        return mark_cancelled(db, brief_id)


def require_open_for_first_submission(brief: RecordingBrief):
    if brief.cancelled:
        raise BriefCancelled(f'Brief {brief.brief_id} has been cancelled')
