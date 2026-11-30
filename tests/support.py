import base64
from contextlib import ExitStack, closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError

from app.guide.delivery import connect_database
from samples.demo import freeze_payload, issue_payload, local_workbench, pcm_wave, submission_payload


class WorkbenchTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(prefix='guide-tests-')
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / 'workflow.sqlite3'
        self.running = ExitStack()
        self.addCleanup(self.running.close)
        self.reopen()

    def reopen(self):
        self.running.close()
        self.client = self.running.enter_context(local_workbench(self.database))

    def count(self, table):
        allowed = {'drafts', 'revisions', 'frozen_scripts', 'briefs', 'receipts', 'originals', 'auditions', 'decisions', 'adopted_spans', 'releases'}
        if table not in allowed:
            raise ValueError('Unknown test table')
        with closing(connect_database(self.database)) as db:
            return db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]

    def error(self, status, code, method, path, payload=None):
        with self.assertRaises(HTTPError) as failure:
            self.client.request(method, path, payload)
        with failure.exception as response:
            self.assertEqual(response.code, status)
            body = json.load(response)
        if code is not None:
            self.assertEqual(body['error'], code)
        return body

    def prepare(self, chapters=None, draft_id='walk'):
        if chapters is None:
            chapters = [('C1', ['门厅', '石碑', '渡口', '石阶']), ('C2', ['归途', '水声'])]
        edits = [
            {'op': 'add_chapter', 'chapter': chapter, 'at': index, 'title': f'第{index + 1}章', 'texts': texts}
            for index, (chapter, texts) in enumerate(chapters)
        ]
        revision = self.client.post('/drafts', {'draft_id': draft_id, 'edits': edits})
        return revision, self.freeze(revision)

    def edit(self, revision, *operations):
        return self.client.post(f"/drafts/{revision['draft_id']}/revisions", {
            'parent_revision': revision['revision_id'], 'edits': list(operations),
        })

    def freeze(self, revision):
        return self.client.post('/freeze', freeze_payload(revision))

    def issue(self, fixed, chapter, start, end):
        return self.client.post('/issue', issue_payload(fixed['frozen_id'], chapter, start, end))

    def submit(self, brief, receipt_id, data):
        return self.client.post('/submit', submission_payload(brief['brief_id'], receipt_id, data))

    def adopt(self, receipt, fixed, passed=True):
        return self.client.post('/adopt', {
            'receipt_id': receipt['receipt_id'], 'frozen_id': fixed['frozen_id'], 'passed': passed,
        })

    def reading(self, fixed, chapter, start, end, receipt_id, frames):
        brief = self.issue(fixed, chapter, start, end)
        receipt = self.submit(brief, receipt_id, pcm_wave(frames))
        decision = self.adopt(receipt, fixed)
        self.assertEqual(decision['status'], 'adopted')
        return receipt, decision

    def release(self, fixed, chapters, decisions):
        return self.client.post('/release', {
            'frozen_id': fixed['frozen_id'], 'chapters': chapters,
            'adoption_ids': [decision['decision_id'] for decision in decisions],
        })

    def original_bytes(self, receipt):
        audio = self.client.get(f"/receipts/{receipt['receipt_id']}/audio")
        self.assertEqual(audio['recording_id'], receipt['recording_id'])
        self.assertEqual(audio['media_type'], 'audio/wav')
        return base64.b64decode(audio['audio_base64'])
