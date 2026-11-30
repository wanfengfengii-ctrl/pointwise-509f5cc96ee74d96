from dataclasses import dataclass
import sqlite3

from app.core import Unprocessable
from app.intake.originals import has_original
from app.intake.receipts import get_receipt
from app.review.coverage import AdoptedSpan
from app.script.freeze import FrozenScript


@dataclass(frozen=True)
class PlaylistClip:
    decision_id: int
    receipt_id: str
    recording_id: int
    start: int
    end: int
    duration_ms: int


@dataclass(frozen=True)
class ChapterPlaylist:
    chapter_id: str
    title: str
    sentence_count: int
    clips: tuple[PlaylistClip, ...]


class InvalidCoverage(Unprocessable):
    code = 'invalid_coverage'


def _chapter_playlist(db, chapter, spans):
    clips = []
    cursor = 0
    sentence_count = len(chapter.sentences)
    for span in sorted(spans, key=lambda span: (span.start, span.end, span.decision_id)):
        if span.start < cursor:
            raise InvalidCoverage(f'Overlapping narration in chapter {chapter.id}')
        if span.start > cursor:
            raise InvalidCoverage(f'Missing narration at sentence {cursor} of chapter {chapter.id}')
        if not span.start < span.end <= sentence_count:
            raise InvalidCoverage(f'Adoption {span.decision_id} is outside chapter {chapter.id}')
        receipt = get_receipt(db, span.receipt_id)
        if not has_original(db, receipt.recording_id):
            raise InvalidCoverage(f'Original unavailable for receipt {receipt.receipt_id}')
        clips.append(PlaylistClip(span.decision_id, span.receipt_id, receipt.recording_id, span.start, span.end, receipt.duration_ms))
        cursor = span.end
    if cursor != sentence_count:
        raise InvalidCoverage(f'Missing narration at sentence {cursor} of chapter {chapter.id}')
    return ChapterPlaylist(chapter.id, chapter.title, sentence_count, tuple(clips))


def build_playlist(db: sqlite3.Connection, frozen: FrozenScript, chapter_ids: list[str], spans: tuple[AdoptedSpan, ...]) -> tuple[ChapterPlaylist, ...]:
    chosen = set(chapter_ids)
    if not chosen or len(chosen) != len(chapter_ids):
        raise InvalidCoverage('Select at least one chapter and list each chapter only once')
    chapters = [chapter for chapter in frozen.structure.chapters if chapter.id in chosen]
    if len(chapters) != len(chosen):
        raise InvalidCoverage('A selected chapter is absent from the frozen script')

    by_chapter = {chapter.id: [] for chapter in chapters}
    for span in spans:
        if span.frozen_id != frozen.frozen_id or span.chapter_id not in by_chapter:
            raise InvalidCoverage(f'Adoption {span.decision_id} does not belong to the selected frozen chapters')
        by_chapter[span.chapter_id].append(span)
    return tuple(_chapter_playlist(db, chapter, by_chapter[chapter.id]) for chapter in chapters)
