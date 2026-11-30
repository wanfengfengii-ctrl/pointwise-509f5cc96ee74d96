from dataclasses import dataclass

from app.brief.register import RecordingBrief
from app.review.audition import AuditionRecord
from app.script.freeze import FrozenScript


@dataclass(frozen=True)
class EligibilityResult:
    adopted: bool
    reason: str | None = None
    chapter_id: str | None = None
    start: int | None = None
    end: int | None = None


def assess_eligibility(brief: RecordingBrief, target: FrozenScript, audition: AuditionRecord) -> EligibilityResult:
    if not audition.passed:
        return EligibilityResult(False, 'audition_failed')

    expected = brief.selection.sentences
    first_key = expected[0].key
    for chapter in target.structure.chapters:
        for index, sentence in enumerate(chapter.sentences):
            if sentence.key == first_key:
                stop = index + len(expected)
                if chapter.sentences[index:stop] == expected:
                    return EligibilityResult(True, chapter_id=chapter.id, start=index, end=stop)
                return EligibilityResult(False, 'script_incompatible')
    return EligibilityResult(False, 'script_incompatible')
