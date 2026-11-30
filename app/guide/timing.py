from dataclasses import dataclass

from app.guide.playlist import ChapterPlaylist, InvalidCoverage, PlaylistClip


@dataclass(frozen=True)
class TimedClip(PlaylistClip):
    start_ms: int


@dataclass(frozen=True)
class ChapterTimeline:
    chapter_id: str
    title: str
    sentence_count: int
    duration_ms: int
    clips: tuple[TimedClip, ...]


def build_chapter_timeline(playlist: ChapterPlaylist) -> ChapterTimeline:
    elapsed = 0
    timed = []
    for clip in playlist.clips:
        if type(clip.duration_ms) is not int or clip.duration_ms < 0:
            raise InvalidCoverage(f'Invalid measured duration for receipt {clip.receipt_id}')
        timed.append(TimedClip(
            decision_id=clip.decision_id,
            receipt_id=clip.receipt_id,
            recording_id=clip.recording_id,
            start=clip.start,
            end=clip.end,
            duration_ms=clip.duration_ms,
            start_ms=elapsed,
        ))
        elapsed += clip.duration_ms
    return ChapterTimeline(playlist.chapter_id, playlist.title, playlist.sentence_count, elapsed, tuple(timed))
