from dataclasses import dataclass

from app.core import InvalidInput, NotFound, identifier, nonempty_text


@dataclass(frozen=True)
class SentenceOccurrence:
    key: str
    text: str


@dataclass(frozen=True)
class Chapter:
    id: str
    title: str
    sentences: tuple[SentenceOccurrence, ...]
    segments: tuple[int, ...]


@dataclass(frozen=True)
class ScriptStructure:
    chapters: tuple[Chapter, ...]


def validate_segments(segments: tuple[int, ...], sentence_count: int):
    if any(type(length) is not int or length <= 0 for length in segments):
        raise InvalidInput('Segment lengths must be positive integers')
    if sum(segments) != sentence_count:
        raise InvalidInput('Segment lengths must cover the chapter exactly')


def validate_structure(structure: ScriptStructure):
    if not structure.chapters:
        raise InvalidInput('A script needs a chapter')
    chapters = set()
    occurrences = set()
    for chapter in structure.chapters:
        identifier(chapter.id, 'chapter')
        nonempty_text(chapter.title, 'title')
        if chapter.id in chapters:
            raise InvalidInput(f'Duplicate chapter {chapter.id}')
        chapters.add(chapter.id)
        validate_segments(chapter.segments, len(chapter.sentences))
        for sentence in chapter.sentences:
            if sentence.key in occurrences:
                raise InvalidInput(f'Duplicate occurrence {sentence.key}')
            occurrences.add(sentence.key)
            nonempty_text(sentence.text, 'sentence')


def get_chapter(structure: ScriptStructure, chapter_id: str) -> Chapter:
    for chapter in structure.chapters:
        if chapter.id == chapter_id:
            return chapter
    raise NotFound(f'Unknown chapter {chapter_id}')


def structure_from_payload(payload: dict) -> ScriptStructure:
    chapters = []
    for chapter in payload['chapters']:
        sentences = tuple(SentenceOccurrence(**sentence) for sentence in chapter['sentences'])
        chapters.append(Chapter(chapter['id'], chapter['title'], sentences, tuple(chapter['segments'])))
    return ScriptStructure(tuple(chapters))
