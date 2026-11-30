from dataclasses import dataclass, replace
from itertools import count

from app.core import InvalidInput, Unprocessable, array, fields, identifier, nonempty_text, number
from app.script.structure import Chapter, ScriptStructure, SentenceOccurrence, validate_segments, validate_structure


@dataclass(frozen=True)
class EditBatch:
    operations: tuple[dict, ...]


class InvalidEdit(Unprocessable):
    code = 'invalid_edit'


def _chapter_index(chapters, chapter_id):
    identifier(chapter_id, 'chapter')
    for position, chapter in enumerate(chapters):
        if chapter.id == chapter_id:
            return position
    raise InvalidEdit(f'Unknown chapter {chapter_id}')


def _index(value, limit, field='at'):
    position = number(value, field)
    if position > limit:
        raise InvalidEdit(f'{field} is outside its available range')
    return position


def _interval(edit, chapter):
    start = _index(edit['start'], len(chapter.sentences), 'start')
    end = _index(edit['end'], len(chapter.sentences), 'end')
    if start >= end:
        raise InvalidEdit('An edit range must contain at least one sentence')
    return start, end


def _pieces(chapter, start, end):
    lengths = []
    position = 0
    for width in chapter.segments:
        stop = position + width
        clipped = min(stop, end) - max(position, start)
        if clipped > 0:
            lengths.append(clipped)
        if stop >= end:
            break
        position = stop
    return tuple(lengths)


def _splice(chapter, start, end, sentences=(), segments=()):
    size = len(chapter.sentences)
    return replace(
        chapter,
        sentences=chapter.sentences[:start] + sentences + chapter.sentences[end:],
        segments=_pieces(chapter, 0, start) + segments + _pieces(chapter, end, size),
    )


def _add_chapter(chapters, edit, mint):
    fields(edit, 'op', 'chapter', 'at', 'title', optional=('texts', 'segments'))
    chapter_id = identifier(edit['chapter'], 'chapter')
    title = nonempty_text(edit['title'], 'title')
    if any(chapter.id == chapter_id for chapter in chapters):
        raise InvalidEdit(f'Duplicate chapter {chapter_id}')
    at = _index(edit['at'], len(chapters))
    sentences = mint(array(edit.get('texts', []), 'texts'))
    default_segments = [len(sentences)] if sentences else []
    segments = tuple(array(edit.get('segments', default_segments), 'segments'))
    validate_segments(segments, len(sentences))
    chapters.insert(at, Chapter(chapter_id, title, sentences, segments))
    return {'op': 'add_chapter', 'chapter': chapter_id, 'count': len(sentences)}


def _transfer(chapters, edit, mint):
    fields(edit, 'op', 'chapter', 'start', 'end', 'to_chapter', 'at')
    source_index = _chapter_index(chapters, edit['chapter'])
    target_index = _chapter_index(chapters, edit['to_chapter'])
    source = chapters[source_index]
    start, end = _interval(edit, source)
    segments = _pieces(source, start, end)
    sentences = source.sentences[start:end]
    if edit['op'] == 'move':
        chapters[source_index] = _splice(source, start, end)
    else:
        sentences = mint(sentence.text for sentence in sentences)
    target = chapters[target_index]
    at = _index(edit['at'], len(target.sentences))
    chapters[target_index] = _splice(target, at, at, sentences, segments)
    return {'op': edit['op'], 'chapter': source.id, 'to_chapter': target.id, 'count': end - start}


def _apply_one(chapters, edit, mint):
    fields(edit, 'op', optional=('chapter', 'at', 'title', 'texts', 'segments', 'start', 'end', 'to_chapter', 'text'))
    operation = edit['op']
    if operation == 'add_chapter':
        return _add_chapter(chapters, edit, mint)
    if operation in ('move', 'copy'):
        return _transfer(chapters, edit, mint)

    match operation:
        case 'move_chapter':
            fields(edit, 'op', 'chapter', 'at')
            index = _chapter_index(chapters, edit['chapter'])
            chapter = chapters.pop(index)
            at = _index(edit['at'], len(chapters))
            chapters.insert(at, chapter)
            return {'op': operation, 'chapter': chapter.id, 'at': at}
        case 'resegment':
            fields(edit, 'op', 'chapter', 'segments')
            index = _chapter_index(chapters, edit['chapter'])
            chapter = chapters[index]
            segments = tuple(array(edit['segments'], 'segments'))
            validate_segments(segments, len(chapter.sentences))
            chapters[index] = replace(chapter, segments=segments)
            return {'op': operation, 'chapter': chapter.id, 'segments': list(segments)}
        case 'insert':
            fields(edit, 'op', 'chapter', 'at', 'texts')
            index = _chapter_index(chapters, edit['chapter'])
            chapter = chapters[index]
            at = _index(edit['at'], len(chapter.sentences))
            texts = array(edit['texts'], 'texts')
            if not texts:
                raise InvalidEdit('Insert needs at least one sentence')
            sentences = mint(texts)
            chapters[index] = _splice(chapter, at, at, sentences, (len(sentences),))
            return {'op': operation, 'chapter': chapter.id, 'count': len(sentences)}
        case 'replace':
            fields(edit, 'op', 'chapter', 'at', 'text')
            index = _chapter_index(chapters, edit['chapter'])
            chapter = chapters[index]
            at = _index(edit['at'], len(chapter.sentences) - 1)
            sentence = replace(chapter.sentences[at], text=nonempty_text(edit['text'], 'text'))
            sentences = chapter.sentences[:at] + (sentence,) + chapter.sentences[at + 1:]
            chapters[index] = replace(chapter, sentences=sentences)
            return {'op': operation, 'chapter': chapter.id, 'count': 1}
        case 'delete':
            fields(edit, 'op', 'chapter', 'start', 'end')
            index = _chapter_index(chapters, edit['chapter'])
            chapter = chapters[index]
            start, end = _interval(edit, chapter)
            chapters[index] = _splice(chapter, start, end)
            return {'op': operation, 'chapter': chapter.id, 'count': end - start}
        case _:
            raise InvalidEdit(f'Unknown edit operation {operation!r}')


def apply_edits(structure: ScriptStructure, batch: EditBatch, revision_id: int):
    chapters = list(structure.chapters)
    serial = count(1)

    def mint(texts):
        return tuple(
            SentenceOccurrence(f'r{revision_id}.{next(serial)}', nonempty_text(text, 'sentence'))
            for text in texts
        )

    if not batch.operations:
        raise InvalidEdit('An edit batch must contain an operation')
    try:
        facts = tuple(_apply_one(chapters, edit, mint) for edit in batch.operations)
        result = ScriptStructure(tuple(chapters))
        validate_structure(result)
    except InvalidInput as exc:
        raise InvalidEdit(str(exc)) from exc
    return result, facts
