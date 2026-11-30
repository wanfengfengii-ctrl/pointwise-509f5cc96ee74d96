from dataclasses import dataclass
import json
import sqlite3

from app.core import NotFound


@dataclass(frozen=True)
class ListenJourney:
    listen_id: int
    release_id: int
    frozen_id: int
    chapter_id: str
    cursor: int
    switch_id: int | None


@dataclass(frozen=True)
class ListenOffer:
    offer_id: int
    listen_id: int
    decision_id: int
    start: int
    end: int
    status: str


@dataclass(frozen=True)
class ListenTake:
    offer_id: int
    listen_id: int
    decision_id: int
    recording_id: int
    start: int
    end: int


@dataclass(frozen=True)
class ListenSwitch:
    switch_id: int
    listen_id: int
    policy: str
    adoption_ids: tuple[int, ...]


class ListenNotFound(NotFound):
    code = 'listen_not_found'


class OfferNotFound(NotFound):
    code = 'offer_not_found'


def init_listen_store(db: sqlite3.Connection):
    db.execute('''
        CREATE TABLE IF NOT EXISTS listens (
            listen_id INTEGER PRIMARY KEY,
            release_id INTEGER NOT NULL REFERENCES releases(release_id),
            frozen_id INTEGER NOT NULL REFERENCES frozen_scripts(frozen_id),
            chapter_id TEXT NOT NULL,
            cursor INTEGER NOT NULL CHECK (cursor >= 0)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS listen_switches (
            switch_id INTEGER PRIMARY KEY,
            listen_id INTEGER NOT NULL UNIQUE REFERENCES listens(listen_id),
            policy TEXT NOT NULL CHECK (policy IN ('replace_offer', 'keep_offer')),
            adoption_ids TEXT NOT NULL
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS listen_offers (
            offer_id INTEGER PRIMARY KEY,
            listen_id INTEGER NOT NULL REFERENCES listens(listen_id),
            decision_id INTEGER NOT NULL REFERENCES decisions(decision_id),
            start INTEGER NOT NULL CHECK (start >= 0),
            end INTEGER NOT NULL CHECK (end > start),
            status TEXT NOT NULL CHECK (status IN ('pending', 'taken', 'dropped', 'stopped'))
        )
    ''')
    db.execute('''
        CREATE UNIQUE INDEX IF NOT EXISTS listen_offers_pending
        ON listen_offers(listen_id) WHERE status = 'pending'
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS listen_takes (
            take_id INTEGER PRIMARY KEY,
            offer_id INTEGER NOT NULL UNIQUE REFERENCES listen_offers(offer_id),
            listen_id INTEGER NOT NULL REFERENCES listens(listen_id),
            decision_id INTEGER NOT NULL REFERENCES decisions(decision_id),
            recording_id INTEGER NOT NULL REFERENCES originals(recording_id),
            start INTEGER NOT NULL CHECK (start >= 0),
            end INTEGER NOT NULL CHECK (end > start)
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS listen_takes_journey ON listen_takes(listen_id, take_id)')


def save_listen(db: sqlite3.Connection, release_id: int, frozen_id: int, chapter_id: str) -> ListenJourney:
    cursor = db.execute('''
        INSERT INTO listens (release_id, frozen_id, chapter_id, cursor) VALUES (?, ?, ?, 0)
    ''', (release_id, frozen_id, chapter_id))
    return ListenJourney(cursor.lastrowid, release_id, frozen_id, chapter_id, 0, None)


def _journey_from_row(row) -> ListenJourney:
    listen_id, release_id, frozen_id, chapter_id, cursor, switch_id = row
    return ListenJourney(listen_id, release_id, frozen_id, chapter_id, cursor, switch_id)


_JOURNEY_ROWS = '''
    SELECT l.listen_id, l.release_id, l.frozen_id, l.chapter_id, l.cursor, s.switch_id
    FROM listens l LEFT JOIN listen_switches s ON s.listen_id = l.listen_id
'''


def find_listen(db: sqlite3.Connection, listen_id: int) -> ListenJourney | None:
    row = db.execute(_JOURNEY_ROWS + ' WHERE l.listen_id = ?', (listen_id,)).fetchone()
    return _journey_from_row(row) if row is not None else None


def get_listen(db: sqlite3.Connection, listen_id: int) -> ListenJourney:
    listen = find_listen(db, listen_id)
    if listen is None:
        raise ListenNotFound(f'Unknown listen {listen_id}')
    return listen


def advance_cursor(db: sqlite3.Connection, listen_id: int, cursor: int):
    db.execute('UPDATE listens SET cursor = ? WHERE listen_id = ?', (cursor, listen_id))


def save_switch(db: sqlite3.Connection, listen_id: int, policy: str, adoption_ids: tuple[int, ...]) -> ListenSwitch:
    cursor = db.execute('''
        INSERT INTO listen_switches (listen_id, policy, adoption_ids) VALUES (?, ?, ?)
    ''', (listen_id, policy, json.dumps(list(adoption_ids))))
    return ListenSwitch(cursor.lastrowid, listen_id, policy, adoption_ids)


def get_switch(db: sqlite3.Connection, switch_id: int) -> ListenSwitch:
    row = db.execute('''
        SELECT listen_id, policy, adoption_ids FROM listen_switches WHERE switch_id = ?
    ''', (switch_id,)).fetchone()
    if row is None:
        raise NotFound(f'Unknown switch {switch_id}')
    listen_id, policy, encoded = row
    return ListenSwitch(switch_id, listen_id, policy, tuple(json.loads(encoded)))


def _offer_from_row(row) -> ListenOffer:
    return ListenOffer(*row)


_OFFER_ROWS = 'SELECT offer_id, listen_id, decision_id, start, end, status FROM listen_offers'


def find_offer(db: sqlite3.Connection, offer_id: int) -> ListenOffer | None:
    row = db.execute(_OFFER_ROWS + ' WHERE offer_id = ?', (offer_id,)).fetchone()
    return _offer_from_row(row) if row is not None else None


def find_pending_offer(db: sqlite3.Connection, listen_id: int) -> ListenOffer | None:
    row = db.execute(_OFFER_ROWS + " WHERE listen_id = ? AND status = 'pending'", (listen_id,)).fetchone()
    return _offer_from_row(row) if row is not None else None


def save_offer(db: sqlite3.Connection, listen_id: int, decision_id: int, start: int, end: int) -> ListenOffer:
    cursor = db.execute('''
        INSERT INTO listen_offers (listen_id, decision_id, start, end, status) VALUES (?, ?, ?, ?, 'pending')
    ''', (listen_id, decision_id, start, end))
    return ListenOffer(cursor.lastrowid, listen_id, decision_id, start, end, 'pending')


def set_offer_status(db: sqlite3.Connection, offer_id: int, status: str):
    db.execute('UPDATE listen_offers SET status = ? WHERE offer_id = ?', (status, offer_id))


def save_take(db: sqlite3.Connection, offer: ListenOffer, recording_id: int) -> ListenTake:
    db.execute('''
        INSERT INTO listen_takes (offer_id, listen_id, decision_id, recording_id, start, end)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (offer.offer_id, offer.listen_id, offer.decision_id, recording_id, offer.start, offer.end))
    return ListenTake(offer.offer_id, offer.listen_id, offer.decision_id, recording_id, offer.start, offer.end)


def _take_from_row(row) -> ListenTake:
    take_id, offer_id, listen_id, decision_id, recording_id, start, end = row
    return ListenTake(offer_id, listen_id, decision_id, recording_id, start, end)


_TAKE_ROWS = 'SELECT take_id, offer_id, listen_id, decision_id, recording_id, start, end FROM listen_takes'


def find_take(db: sqlite3.Connection, offer_id: int) -> ListenTake | None:
    row = db.execute(_TAKE_ROWS + ' WHERE offer_id = ?', (offer_id,)).fetchone()
    return _take_from_row(row) if row is not None else None


def list_takes(db: sqlite3.Connection, listen_id: int) -> tuple[ListenTake, ...]:
    rows = db.execute(_TAKE_ROWS + ' WHERE listen_id = ? ORDER BY take_id', (listen_id,))
    return tuple(_take_from_row(row) for row in rows)
