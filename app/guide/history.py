from dataclasses import asdict
import sqlite3

from app.core import NotFound
from app.guide.snapshots import ReleaseSnapshot, load_snapshot
from app.intake.originals import OriginalRecording, get_original


class ReleaseNotFound(NotFound):
    code = 'release_not_found'


def get_release(db: sqlite3.Connection, release_id: int) -> ReleaseSnapshot:
    snapshot = load_snapshot(db, release_id)
    if snapshot is None:
        raise ReleaseNotFound(f'Unknown release {release_id}')
    return snapshot


def get_release_audio(db: sqlite3.Connection, release_id: int, recording_id: int) -> OriginalRecording:
    snapshot = get_release(db, release_id)
    for chapter in snapshot.chapters:
        if any(clip.recording_id == recording_id for clip in chapter.clips):
            return get_original(db, recording_id)
    raise NotFound(f'Recording {recording_id} is outside release {release_id}')


def release_payload(snapshot: ReleaseSnapshot) -> dict:
    payload = asdict(snapshot)
    for chapter in payload['chapters']:
        for clip in chapter['clips']:
            recording_id = clip['recording_id']
            clip['audio_path'] = f'/releases/{snapshot.release_id}/audio/{recording_id}'
    return payload
