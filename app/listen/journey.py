import sqlite3

from app.core import Conflict, NotFound, transaction
from app.guide.history import get_release
from app.guide.timing import ChapterTimeline
from app.intake.originals import get_original
from app.intake.receipts import get_receipt
from app.listen.chapters import release_chapter
from app.listen.store import (
    ListenJourney,
    ListenOffer,
    ListenTake,
    OfferNotFound,
    advance_cursor,
    find_offer,
    find_pending_offer,
    find_take,
    get_listen,
    get_switch,
    list_takes,
    save_listen,
    save_offer,
    save_take,
    set_offer_status,
)
from app.listen.switching import SWITCH_POLICY, choose_candidate
from app.review.decisions import get_decision


class OfferInactive(Conflict):
    code = 'offer_inactive'


def open_listen(db: sqlite3.Connection, release_id: int, chapter_id: str) -> dict:
    with transaction(db):
        snapshot = get_release(db, release_id)
        if not any(chapter.chapter_id == chapter_id for chapter in snapshot.chapters):
            raise NotFound(f'Release {release_id} has no chapter {chapter_id}')
        listen = save_listen(db, release_id, snapshot.frozen_id, chapter_id)
        return {'listen_id': listen.listen_id, 'cursor': listen.cursor}


def offer_payload(offer: ListenOffer) -> dict:
    return {
        'offer_id': offer.offer_id,
        'decision_id': offer.decision_id,
        'start': offer.start,
        'end': offer.end,
    }


def take_payload(take: ListenTake) -> dict:
    return {
        'offer_id': take.offer_id,
        'decision_id': take.decision_id,
        'recording_id': take.recording_id,
        'start': take.start,
        'end': take.end,
    }


def _next_span(db: sqlite3.Connection, listen: ListenJourney, chapter: ChapterTimeline):
    if listen.switch_id is None:
        for clip in chapter.clips:
            if clip.start == listen.cursor:
                return clip.decision_id, clip.start, clip.end
        raise OfferInactive(f'Release chapter {listen.chapter_id} has no clip at sentence {listen.cursor}')
    switch = get_switch(db, listen.switch_id)
    spans = [get_decision(db, adoption_id).coverage for adoption_id in switch.adoption_ids]
    chosen = choose_candidate(spans, listen.cursor, chapter.sentence_count)
    if chosen is None:
        raise OfferInactive(f'No candidate can finish chapter {listen.chapter_id} from sentence {listen.cursor}')
    return chosen.decision_id, chosen.start, chosen.end


def request_offer(db: sqlite3.Connection, listen_id: int) -> dict:
    with transaction(db):
        listen = get_listen(db, listen_id)
        pending = find_pending_offer(db, listen_id)
        if pending is not None:
            return offer_payload(pending)
        chapter = release_chapter(db, listen)
        if listen.cursor >= chapter.sentence_count:
            return {'status': 'complete'}
        decision_id, start, end = _next_span(db, listen, chapter)
        return offer_payload(save_offer(db, listen_id, decision_id, start, end))


def _require_own_offer(db: sqlite3.Connection, listen_id: int, offer_id: int) -> ListenOffer:
    offer = find_offer(db, offer_id)
    if offer is None or offer.listen_id != listen_id:
        raise OfferNotFound(f'Unknown offer {offer_id} for listen {listen_id}')
    return offer


def _recording_for_decision(db: sqlite3.Connection, decision_id: int) -> int:
    decision = get_decision(db, decision_id)
    if decision.coverage is None:
        raise OfferInactive(f'Decision {decision_id} has no adopted range')
    return get_receipt(db, decision.coverage.receipt_id).recording_id


def take_offer(db: sqlite3.Connection, listen_id: int, offer_id: int) -> tuple[ListenTake, bytes]:
    with transaction(db):
        listen = get_listen(db, listen_id)
        offer = _require_own_offer(db, listen.listen_id, offer_id)
        if offer.status == 'taken':
            take = find_take(db, offer_id)
            return take, get_original(db, take.recording_id).data
        if offer.status != 'pending':
            raise OfferInactive(f'Offer {offer_id} is no longer claimable')
        recording_id = _recording_for_decision(db, offer.decision_id)
        original = get_original(db, recording_id)
        take = save_take(db, offer, recording_id)
        set_offer_status(db, offer_id, 'taken')
        advance_cursor(db, listen_id, offer.end)
        return take, original.data


def drop_offer(db: sqlite3.Connection, listen_id: int, offer_id: int) -> dict:
    with transaction(db):
        listen = get_listen(db, listen_id)
        offer = _require_own_offer(db, listen.listen_id, offer_id)
        if offer.status != 'pending':
            raise OfferInactive(f'Offer {offer_id} is no longer the active offer')
        set_offer_status(db, offer_id, 'dropped')
        return {'offer_id': offer_id, 'cursor': listen.cursor}


def get_listen_view(db: sqlite3.Connection, listen_id: int) -> dict:
    listen = get_listen(db, listen_id)
    pending = find_pending_offer(db, listen_id)
    takes = list_takes(db, listen_id)
    return {
        'listen_id': listen.listen_id,
        'release_id': listen.release_id,
        'frozen_id': listen.frozen_id,
        'chapter_id': listen.chapter_id,
        'cursor': listen.cursor,
        'policy': SWITCH_POLICY,
        'switch_id': listen.switch_id,
        'offer': offer_payload(pending) if pending is not None else None,
        'takes': [take_payload(take) for take in takes],
    }


__all__ = [
    'drop_offer',
    'get_listen_view',
    'open_listen',
    'request_offer',
    'take_offer',
    'take_payload',
]
