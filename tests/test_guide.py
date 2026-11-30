import base64
from contextlib import closing

from app.guide.delivery import connect_database, initialize_workbench
from samples.demo import pcm_wave, submission_payload
from tests.support import WorkbenchTest


class GuideTests(WorkbenchTest):
    def first_chapter_tracks(self, fixed):
        return (
            self.reading(fixed, 'C1', 0, 2, 'first-part', 3200),
            self.reading(fixed, 'C1', 2, 4, 'second-part', 5200),
        )

    def test_v7_history_after_revision_and_reopen(self):
        revision, fixed = self.prepare()
        (first, one), (second, two) = self.first_chapter_tracks(fixed)
        published = self.release(fixed, ['C1'], [one, two])
        timeline = published['chapters'][0]
        self.assertEqual([clip['start_ms'] for clip in timeline['clips']], [0, 400])
        self.assertEqual([clip['duration_ms'] for clip in timeline['clips']], [400, 650])
        self.assertEqual(timeline['duration_ms'], 1050)
        self.assertEqual([clip['recording_id'] for clip in timeline['clips']], [first['recording_id'], second['recording_id']])
        updated = self.edit(revision, {'op': 'move_chapter', 'chapter': 'C2', 'at': 0})
        newer = self.freeze(updated)
        self.assertEqual([c['id'] for c in newer['structure']['chapters']], ['C2', 'C1'])
        self.reopen()
        history = self.client.get(f"/releases/{published['release_id']}")
        self.assertEqual(history, published)
        self.assertEqual(history['frozen_id'], fixed['frozen_id'])
        self.assertEqual(history['revision_id'], revision['revision_id'])
        for clip, frames in zip(history['chapters'][0]['clips'], [3200, 5200], strict=True):
            audio = self.client.get(clip['audio_path'])
            self.assertEqual(audio['recording_id'], clip['recording_id'])
            self.assertEqual(base64.b64decode(audio['audio_base64']), pcm_wave(frames))

    def test_v7_reversed_input_and_chapter_reset(self):
        _, fixed = self.prepare()
        (_, one), (_, two) = self.first_chapter_tracks(fixed)
        _, three = self.reading(fixed, 'C2', 0, 2, 'closing', 800)
        published = self.release(fixed, ['C2', 'C1'], [three, two, one])
        self.assertEqual([chapter['chapter_id'] for chapter in published['chapters']], ['C1', 'C2'])
        first, second = published['chapters']
        self.assertEqual([clip['receipt_id'] for clip in first['clips']], ['first-part', 'second-part'])
        self.assertEqual([clip['start_ms'] for clip in first['clips']], [0, 400])
        self.assertEqual(first['duration_ms'], 1050)
        self.assertEqual([clip['start_ms'] for clip in second['clips']], [0])
        self.assertEqual(second['duration_ms'], 100)
        self.assertEqual(self.client.get(f"/releases/{published['release_id']}"), published)

    def test_v7_unknown_release_and_unpublished_audio(self):
        self.error(404, 'release_not_found', 'GET', '/releases/800')
        _, fixed = self.prepare()
        _, first = self.reading(fixed, 'C1', 0, 4, 'first', 800)
        unrelated, _ = self.reading(fixed, 'C2', 0, 2, 'unrelated', 800)
        release = self.release(fixed, ['C1'], [first])
        self.error(404, 'not_found', 'GET', f"/releases/{release['release_id']}/audio/{unrelated['recording_id']}")

    def test_v7_initialize_twice(self):
        with closing(connect_database(self.database)) as db:
            initialize_workbench(db)
            initialize_workbench(db)
        for table in ('drafts', 'revisions', 'briefs', 'receipts', 'decisions', 'releases'):
            self.assertEqual(self.count(table), 0)
        revision, fixed = self.prepare()
        brief = self.issue(fixed, 'C1', 0, 4)
        original = pcm_wave(800)
        receipt = self.submit(brief, 'retained', original)
        decision = self.adopt(receipt, fixed)
        release = self.release(fixed, ['C1'], [decision])
        updated = self.edit(revision, {'op': 'replace', 'chapter': 'C1', 'at': 1, 'text': '勘误石碑'})
        frozen_update = self.freeze(updated)
        cancelled = self.client.post(f"/briefs/{brief['brief_id']}/cancel", {})
        with closing(connect_database(self.database)) as db:
            initialize_workbench(db)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.reopen()
        self.assertEqual(self.client.get('/drafts/walk')['revision_id'], updated['revision_id'])
        self.assertEqual(self.client.get(f"/fixed/{frozen_update['frozen_id']}"), frozen_update)
        self.assertEqual(self.client.get(f"/briefs/{brief['brief_id']}"), cancelled)
        self.assertTrue(cancelled['cancelled'])
        self.assertEqual(self.client.get(f"/releases/{release['release_id']}"), release)
        self.assertEqual(self.client.get('/receipts/retained'), dict(receipt, decisions=[decision]))
        self.assertEqual(self.submit(brief, 'retained', original), receipt)
        self.error(409, 'brief_cancelled', 'POST', '/submit', submission_payload(brief['brief_id'], 'new', original))
        self.assertEqual(self.original_bytes(receipt), original)
        self.assertEqual(self.count('receipts'), 1)
        self.assertEqual(self.count('releases'), 1)

    def test_v8_gap_rejects_new_release_keeps_old(self):
        revision, fixed = self.prepare()
        _, old_adoption = self.reading(fixed, 'C1', 0, 4, 'old-complete', 800)
        old_release = self.release(fixed, ['C1'], [old_adoption])
        newer = self.freeze(self.edit(revision, {'op': 'resegment', 'chapter': 'C1', 'segments': [2, 2]}))
        _, partial = self.reading(newer, 'C1', 0, 2, 'partial', 800)
        rejected = self.error(422, 'invalid_coverage', 'POST', '/release', {
            'frozen_id': newer['frozen_id'], 'chapters': ['C1'], 'adoption_ids': [partial['decision_id']],
        })
        self.assertIn('Missing narration', rejected['message'])
        self.assertEqual(self.count('releases'), 1)
        self.assertEqual(self.client.get(f"/releases/{old_release['release_id']}"), old_release)

    def test_v8_overlap(self):
        revision, fixed = self.prepare([('C1', ['A', 'B', 'C'])])
        _, full = self.reading(fixed, 'C1', 0, 3, 'complete', 800)
        archived = self.release(fixed, ['C1'], [full])
        target = self.freeze(self.edit(revision, {'op': 'resegment', 'chapter': 'C1', 'segments': [1, 2]}))
        _, left = self.reading(target, 'C1', 0, 2, 'left', 800)
        _, right = self.reading(target, 'C1', 1, 3, 'right', 800)
        rejected = self.error(422, 'invalid_coverage', 'POST', '/release', {
            'frozen_id': target['frozen_id'], 'chapters': ['C1'], 'adoption_ids': [right['decision_id'], left['decision_id']],
        })
        self.assertIn('Overlapping narration', rejected['message'])
        self.assertEqual(self.count('releases'), 1)
        self.assertEqual(self.client.get(f"/releases/{archived['release_id']}"), archived)

    def test_v8_foreign_adoption(self):
        revision, fixed = self.prepare()
        _, earlier = self.reading(fixed, 'C1', 0, 4, 'earlier', 800)
        archived = self.release(fixed, ['C1'], [earlier])
        target = self.freeze(self.edit(revision, {'op': 'resegment', 'chapter': 'C1', 'segments': [2, 2]}))
        self.error(422, 'invalid_coverage', 'POST', '/release', {
            'frozen_id': target['frozen_id'], 'chapters': ['C1'], 'adoption_ids': [earlier['decision_id']],
        })
        self.assertEqual(self.count('releases'), 1)
        self.assertEqual(self.client.get(f"/releases/{archived['release_id']}"), archived)

    def test_empty_chapter_timeline(self):
        _, fixed = self.prepare([('C1', [])])
        released = self.release(fixed, ['C1'], [])
        self.assertEqual(released['chapters'], [
            {'chapter_id': 'C1', 'title': '第1章', 'sentence_count': 0, 'duration_ms': 0, 'clips': []},
        ])
