import argparse
import base64
from contextlib import closing
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3

from app.brief.cancellation import cancel_brief
from app.brief.issue import issue_brief
from app.brief.register import get_brief, init_brief_store
from app.core import InvalidInput, NotFound, WorkbenchError, array, fields, identifier, number, transaction
from app.guide.history import get_release, get_release_audio, release_payload
from app.guide.publication import release_guide
from app.guide.snapshots import init_release_store
from app.intake.media import InvalidRecording
from app.intake.originals import get_original, init_original_store
from app.intake.receipts import get_receipt, init_receipt_store
from app.intake.submissions import submit_recording
from app.listen.journey import drop_offer, get_listen_view, open_listen, request_offer, take_offer, take_payload
from app.listen.store import init_listen_store
from app.listen.switching import switch_candidates
from app.review.audition import init_audition_store
from app.review.coverage import init_coverage_store
from app.review.decisions import adopt_receipt, get_decision, init_decision_store, list_receipt_decisions
from app.script.drafts import get_draft_head, init_draft_store
from app.script.edits import EditBatch
from app.script.freeze import freeze_script, get_frozen_script, init_frozen_store
from app.script.revisions import commit_revision, get_revision, init_revision_store


_MAX_BODY_BYTES = 2 * 1024 * 1024


def connect_database(database: str | Path) -> sqlite3.Connection:
    db = sqlite3.connect(database, isolation_level=None)
    try:
        db.execute('PRAGMA foreign_keys = ON')
    except BaseException:
        db.close()
        raise
    return db


def initialize_workbench(db: sqlite3.Connection):
    db.execute('PRAGMA foreign_keys = ON')
    with transaction(db):
        init_draft_store(db)
        init_revision_store(db)
        init_frozen_store(db)
        init_brief_store(db)
        init_original_store(db)
        init_receipt_store(db)
        init_audition_store(db)
        init_decision_store(db)
        init_coverage_store(db)
        init_release_store(db)
        init_listen_store(db)


def _path_id(raw):
    if re.fullmatch(r'[1-9][0-9]{0,18}', raw) is None:
        raise InvalidInput('Invalid numeric identifier')
    return number(int(raw), 'identifier', 1)


def _audio_payload(recording):
    return {
        'recording_id': recording.recording_id,
        'media_type': 'audio/wav',
        'audio_base64': base64.b64encode(recording.data).decode('ascii'),
    }


def _decode_audio(value):
    if not isinstance(value, str):
        raise InvalidRecording('audio_base64 must be a string')
    try:
        return base64.b64decode(value, validate=True)
    except ValueError as exc:
        raise InvalidRecording('Invalid Base64 audio') from exc


def _read_route(db, parts):
    match parts:
        case ['drafts', draft_id]:
            return asdict(get_draft_head(db, identifier(draft_id, 'draft_id')))
        case ['revisions', revision_id]:
            return asdict(get_revision(db, _path_id(revision_id)))
        case ['fixed', frozen_id]:
            return asdict(get_frozen_script(db, _path_id(frozen_id)))
        case ['briefs', brief_id]:
            return asdict(get_brief(db, _path_id(brief_id)))
        case ['receipts', receipt_id]:
            receipt = asdict(get_receipt(db, identifier(receipt_id, 'receipt_id')))
            receipt['decisions'] = [asdict(item) for item in list_receipt_decisions(db, receipt_id)]
            return receipt
        case ['receipts', receipt_id, 'audio']:
            receipt = get_receipt(db, identifier(receipt_id, 'receipt_id'))
            return _audio_payload(get_original(db, receipt.recording_id))
        case ['decisions', decision_id]:
            return asdict(get_decision(db, _path_id(decision_id)))
        case ['releases', release_id]:
            return release_payload(get_release(db, _path_id(release_id)))
        case ['releases', release_id, 'audio', recording_id]:
            return _audio_payload(get_release_audio(db, _path_id(release_id), _path_id(recording_id)))
        case ['listens', listen_id]:
            return get_listen_view(db, _path_id(listen_id))
        case _:
            raise NotFound('Unknown route')


def _batch(body):
    return EditBatch(tuple(array(body['edits'], 'edits')))


def _write_route(db, parts, body):
    match parts:
        case ['drafts']:
            fields(body, 'draft_id', 'edits')
            draft_id = identifier(body['draft_id'], 'draft_id')
            return asdict(commit_revision(db, draft_id, None, _batch(body)))
        case ['drafts', draft_id, 'revisions']:
            fields(body, 'parent_revision', 'edits')
            parent = number(body['parent_revision'], 'parent_revision', 1)
            return asdict(commit_revision(db, identifier(draft_id, 'draft_id'), parent, _batch(body)))
        case ['freeze']:
            fields(body, 'draft_id', 'revision_id')
            draft_id = identifier(body['draft_id'], 'draft_id')
            revision = number(body['revision_id'], 'revision_id', 1)
            return asdict(freeze_script(db, draft_id, revision))
        case ['issue']:
            fields(body, 'frozen_id', 'start', 'end')
            frozen = number(body['frozen_id'], 'frozen_id', 1)
            return asdict(issue_brief(db, frozen, body['start'], body['end']))
        case ['briefs', brief_id, 'cancel']:
            fields(body)
            return asdict(cancel_brief(db, _path_id(brief_id)))
        case ['submit']:
            fields(body, 'brief_id', 'receipt_id', 'audio_base64')
            brief = number(body['brief_id'], 'brief_id', 1)
            receipt = identifier(body['receipt_id'], 'receipt_id')
            return asdict(submit_recording(db, brief, receipt, _decode_audio(body['audio_base64'])))
        case ['adopt']:
            fields(body, 'receipt_id', 'frozen_id', 'passed')
            receipt = identifier(body['receipt_id'], 'receipt_id')
            frozen = number(body['frozen_id'], 'frozen_id', 1)
            return asdict(adopt_receipt(db, receipt, frozen, body['passed']))
        case ['release']:
            fields(body, 'frozen_id', 'chapters', 'adoption_ids')
            frozen = number(body['frozen_id'], 'frozen_id', 1)
            chapters = [identifier(chapter, 'chapter') for chapter in array(body['chapters'], 'chapters')]
            adoptions = [number(item, 'adoption_id', 1) for item in array(body['adoption_ids'], 'adoption_ids')]
            return release_payload(release_guide(db, frozen, chapters, adoptions))
        case ['listens']:
            fields(body, 'release_id', 'chapter_id')
            release = number(body['release_id'], 'release_id', 1)
            chapter = identifier(body['chapter_id'], 'chapter_id')
            return open_listen(db, release, chapter)
        case ['listens', listen_id, 'offer']:
            fields(body)
            return request_offer(db, _path_id(listen_id))
        case ['listens', listen_id, 'take']:
            fields(body, 'offer_id')
            take, audio = take_offer(db, _path_id(listen_id), number(body['offer_id'], 'offer_id', 1))
            return take_payload(take) | {'audio_base64': base64.b64encode(audio).decode('ascii')}
        case ['listens', listen_id, 'drop']:
            fields(body, 'offer_id')
            return drop_offer(db, _path_id(listen_id), number(body['offer_id'], 'offer_id', 1))
        case ['listens', listen_id, 'switch']:
            fields(body, 'adoption_ids')
            adoptions = [number(item, 'adoption_id', 1) for item in array(body['adoption_ids'], 'adoption_ids')]
            return switch_candidates(db, _path_id(listen_id), adoptions)
        case _:
            raise NotFound('Unknown route')


def make_workbench_handler(database: str | Path) -> type[BaseHTTPRequestHandler]:
    class WorkbenchHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            if args and len(args) >= 2 and args[1] == '200':
                return
            super().log_message(format, *args)

        def _send_json(self, status, result):
            encoded = json.dumps(result, separators=(',', ':')).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def _request_json(self):
            raw_length = self.headers.get('Content-Length', '')
            if re.fullmatch(r'[0-9]{1,9}', raw_length) is None:
                raise InvalidInput('A valid Content-Length is required')
            length = int(raw_length)
            if length > _MAX_BODY_BYTES:
                raise InvalidInput('Request body exceeds 2 MiB')
            data = self.rfile.read(length)
            if len(data) != length:
                raise InvalidInput('Incomplete request body')
            try:
                return json.loads(data.decode('utf-8'))
            except ValueError as exc:
                raise InvalidInput('Expected UTF-8 JSON') from exc

        def _handle(self, *, write):
            try:
                if not self.path.startswith('/') or '?' in self.path or '#' in self.path:
                    raise NotFound('Unknown route')
                parts = self.path[1:].split('/')
                with closing(connect_database(database)) as db:
                    if write:
                        result = _write_route(db, parts, self._request_json())
                    else:
                        with transaction(db, write=False):
                            result = _read_route(db, parts)
            except WorkbenchError as exc:
                self._send_json(exc.status, {'error': exc.code, 'message': str(exc)})
                return
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                    raise
                self._send_json(503, {'error': 'store_busy', 'message': 'The workbench store is busy'})
                return
            self._send_json(200, result)

        def do_GET(self):
            self._handle(write=False)

        def do_POST(self):
            self._handle(write=True)

    return WorkbenchHandler


def workbench_server(database: str | Path, port: int) -> ThreadingHTTPServer:
    with closing(connect_database(database)) as db:
        initialize_workbench(db)
    return ThreadingHTTPServer(('127.0.0.1', port), make_workbench_handler(database))


def serve_workbench(database: str | Path, port: int = 8765):
    with workbench_server(database, port) as server:
        print(f'Workbench listening at http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


def main():
    parser = argparse.ArgumentParser(description='Serve the local spoken-guide workbench')
    parser.add_argument('--database', type=Path, default=Path('workbench.sqlite3'))
    parser.add_argument('--port', type=int, default=8765)
    options = parser.parse_args()
    serve_workbench(options.database, options.port)


if __name__ == '__main__':
    main()
