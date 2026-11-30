import sqlite3

from app.core import Conflict, Unprocessable, transaction
from app.intake.originals import has_original
from app.intake.receipts import get_receipt
from app.listen.chapters import release_chapter
from app.listen.store import (
    find_pending_offer,
    get_listen,
    save_switch,
    set_offer_status,
)
from app.review.coverage import AdoptedSpan
from app.review.decisions import find_decision


# The whole service publishes and applies a single policy for the old pending
# offer once a switch succeeds. 'replace_offer' stops an unclaimed old offer at
# switch time and only guarantees the tail from the current claimed cursor;
# 'keep_offer' would keep that old offer claimable or droppable and would also
# guarantee the tail from the position reached by taking it.
SWITCH_POLICY = 'replace_offer'


class AlreadySwitched(Conflict):
    code = 'already_switched'


class NoFeasibleTail(Conflict):
    code = 'no_feasible_tail'


class InvalidAdoption(Unprocessable):
    code = 'invalid_adoption'


def reaches_chapter_end(position: int, spans: list[AdoptedSpan], sentence_count: int) -> bool:
    reached = {position}
    stack = [position]
    while stack:
        cursor = stack.pop()
        for span in spans:
            if span.start == cursor and span.end not in reached:
                reached.add(span.end)
                stack.append(span.end)
    return sentence_count in reached


def choose_candidate(spans: list[AdoptedSpan], cursor: int, sentence_count: int) -> AdoptedSpan | None:
    for span in spans:
        if span.start == cursor and reaches_chapter_end(span.end, spans, sentence_count):
            return span
    return None


def _candidate_span(db: sqlite3.Connection, listen, adoption_id: int) -> AdoptedSpan:
    decision = find_decision(db, adoption_id)
    if decision is None or decision.status != 'adopted' or decision.coverage is None:
        raise InvalidAdoption(f'Adoption {adoption_id} is not an adopted decision')
    span = decision.coverage
    if span.frozen_id != listen.frozen_id:
        raise InvalidAdoption(f'Adoption {adoption_id} belongs to a different frozen script')
    if span.chapter_id != listen.chapter_id:
        raise InvalidAdoption(f'Adoption {adoption_id} belongs to a different chapter')
    receipt = get_receipt(db, span.receipt_id)
    if not has_original(db, receipt.recording_id):
        raise InvalidAdoption(f'Adoption {adoption_id} has no usable original')
    return span


def switch_candidates(db: sqlite3.Connection, listen_id: int, adoption_ids: list[int]) -> dict:
    with transaction(db):
        listen = get_listen(db, listen_id)
        if listen.switch_id is not None:
            raise AlreadySwitched(f'Listen {listen_id} has already switched')
        if len(set(adoption_ids)) != len(adoption_ids):
            raise InvalidAdoption('List each adoption only once')
        spans = [_candidate_span(db, listen, adoption_id) for adoption_id in adoption_ids]
        chapter = release_chapter(db, listen)
        pending = find_pending_offer(db, listen_id)
        positions = {listen.cursor}
        if SWITCH_POLICY == 'keep_offer' and pending is not None:
            positions.add(pending.end)
        for position in sorted(positions):
            if not reaches_chapter_end(position, spans, chapter.sentence_count):
                raise NoFeasibleTail(
                    f'No feasible tail from sentence {position} of chapter {listen.chapter_id}'
                )
        switch = save_switch(db, listen_id, SWITCH_POLICY, tuple(adoption_ids))
        if SWITCH_POLICY == 'replace_offer' and pending is not None:
            set_offer_status(db, pending.offer_id, 'stopped')
        return {'switch_id': switch.switch_id, 'policy': switch.policy, 'cursor': listen.cursor}
