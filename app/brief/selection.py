from dataclasses import dataclass

from app.core import InvalidInput, NotFound, Unprocessable, fields, identifier, number
from app.script.freeze import FrozenScript
from app.script.structure import SentenceOccurrence, get_chapter


@dataclass(frozen=True)
class BriefSelection:
    chapter_id: str
    start: int
    end: int
    sentences: tuple[SentenceOccurrence, ...]


class InvalidBriefRange(Unprocessable):
    code = 'invalid_range'


def _endpoint(value):
    fields(value, 'chapter', 'index')
    return identifier(value['chapter'], 'chapter'), number(value['index'], 'index')


def select_range(frozen: FrozenScript, start: dict, end: dict) -> BriefSelection:
    try:
        start_chapter, first = _endpoint(start)
        end_chapter, stop = _endpoint(end)
        if start_chapter != end_chapter:
            raise InvalidBriefRange('A brief must stay within one chapter')
        chapter = get_chapter(frozen.structure, start_chapter)
    except (InvalidInput, NotFound) as exc:
        raise InvalidBriefRange(str(exc)) from exc
    if not first < stop <= len(chapter.sentences):
        raise InvalidBriefRange('A brief needs a nonempty range within its chapter')
    return BriefSelection(chapter.id, first, stop, chapter.sentences[first:stop])
