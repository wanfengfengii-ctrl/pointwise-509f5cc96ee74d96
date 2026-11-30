from samples.demo import pcm_wave
from tests.support import WorkbenchTest


class ReviewTests(WorkbenchTest):
    def prepare_pair(self, draft_id='pair'):
        revision, fixed = self.prepare([('C1', ['A', 'B']), ('C2', ['X'])], draft_id)
        return revision, self.issue(fixed, 'C1', 0, 2)

    def assert_coverage(self, decision, receipt, target, chapter, start, end):
        self.assertEqual(decision['status'], 'adopted')
        self.assertIsNone(decision['reason'])
        self.assertEqual(decision['coverage'], {
            'decision_id': decision['decision_id'], 'receipt_id': receipt['receipt_id'],
            'frozen_id': target['frozen_id'], 'chapter_id': chapter, 'start': start, 'end': end,
        })

    def assert_declined(self, decision, receipt, reason='script_incompatible'):
        self.assertEqual(decision['status'], 'rejected')
        self.assertEqual(decision['reason'], reason)
        self.assertIsNone(decision['coverage'])
        self.assertEqual(self.client.get(f"/decisions/{decision['decision_id']}"), decision)
        self.assertEqual(self.client.get(f"/receipts/{receipt['receipt_id']}"), dict(receipt, decisions=[decision]))

    def test_v5_recut(self):
        revision, brief = self.prepare_pair()
        revised = self.edit(revision, {'op': 'resegment', 'chapter': 'C1', 'segments': [1, 1]})
        target = self.freeze(revised)
        self.assertEqual(target['structure']['chapters'][0]['segments'], [1, 1])
        self.assertEqual(target['structure']['chapters'][0]['sentences'], brief['selection']['sentences'])
        data = pcm_wave(3200)
        receipt = self.submit(brief, 'recut', data)
        decision = self.adopt(receipt, target)
        self.assert_coverage(decision, receipt, target, 'C1', 0, 2)
        published = self.release(target, ['C1'], [decision])
        clips = published['chapters'][0]['clips']
        self.assertEqual([(clip['recording_id'], clip['start_ms'], clip['duration_ms']) for clip in clips], [(receipt['recording_id'], 0, 400)])
        self.assertEqual(self.client.get('/receipts/recut')['decisions'], [decision])
        self.assertEqual(self.original_bytes(receipt), data)
        self.assertEqual(self.count('originals'), 1)

    def test_v5_block_move(self):
        revision, brief = self.prepare_pair()
        revised = self.edit(revision, {'op': 'move', 'chapter': 'C1', 'start': 0, 'end': 2, 'to_chapter': 'C2', 'at': 1})
        target = self.freeze(revised)
        self.assertEqual(target['structure']['chapters'][1]['sentences'][1:], brief['selection']['sentences'])
        receipt = self.submit(brief, 'moved', pcm_wave(3200))
        decision = self.adopt(receipt, target)
        self.assert_coverage(decision, receipt, target, 'C2', 1, 3)
        _, opening = self.reading(target, 'C2', 0, 1, 'opening', 800)
        released = self.release(target, ['C2'], [decision, opening])
        self.assertEqual([clip['receipt_id'] for clip in released['chapters'][0]['clips']], ['opening', 'moved'])
        self.assertEqual([clip['start_ms'] for clip in released['chapters'][0]['clips']], [0, 100])

    def test_v6_inserted_sentence(self):
        revision, brief = self.prepare_pair()
        target = self.freeze(self.edit(revision, {'op': 'insert', 'chapter': 'C1', 'at': 1, 'texts': ['C']}))
        data = pcm_wave(800)
        receipt = self.submit(brief, 'inserted', data)
        decision = self.adopt(receipt, target)
        self.assert_declined(decision, receipt)
        self.assertEqual(self.original_bytes(receipt), data)
        self.assertEqual(self.count('adopted_spans'), 0)

    def test_v6_copy_move(self):
        observations = []
        for label, moved_index in [('original', 1), ('copy', 2)]:
            revision, brief = self.prepare_pair(draft_id=label)
            revised = self.edit(
                revision,
                {'op': 'copy', 'chapter': 'C1', 'start': 1, 'end': 2, 'to_chapter': 'C1', 'at': 2},
                {'op': 'move', 'chapter': 'C1', 'start': moved_index, 'end': moved_index + 1, 'to_chapter': 'C2', 'at': 1},
                {'op': 'resegment', 'chapter': 'C1', 'segments': [2]},
            )
            target = self.freeze(revised)
            chapters = target['structure']['chapters']
            observations.append((revised['edit_facts'], [(c['segments'], [s['text'] for s in c['sentences']]) for c in chapters]))
            original_b = brief['selection']['sentences'][1]['key']
            keys = (chapters[0]['sentences'][1]['key'], chapters[1]['sentences'][1]['key'])
            self.assertNotEqual(*keys)
            self.assertEqual(keys[1 if label == 'original' else 0], original_b)

            data = pcm_wave(800)
            receipt = self.submit(brief, label, data)
            decision = self.adopt(receipt, target)
            if label == 'original':
                self.assert_declined(decision, receipt)
                for adoption_ids in ([], [decision['decision_id']]):
                    self.error(422, 'invalid_coverage', 'POST', '/release', {
                        'frozen_id': target['frozen_id'], 'chapters': ['C1'], 'adoption_ids': adoption_ids,
                    })
                self.assertEqual(self.count('releases'), 0)
                self.assertEqual(self.count('adopted_spans'), 0)
            else:
                self.assert_coverage(decision, receipt, target, 'C1', 0, 2)
                released = self.release(target, ['C1'], [decision])
                self.assertEqual(released['chapters'][0]['clips'][0]['recording_id'], receipt['recording_id'])
            self.assertEqual(self.submit(brief, label, data), receipt)
            self.assertEqual(self.client.get(f'/receipts/{label}'), dict(receipt, decisions=[decision]))
            self.assertEqual(self.original_bytes(receipt), data)
        self.assertEqual(observations[0], observations[1])
        self.assertEqual(self.count('originals'), 2)
        self.assertEqual(self.count('receipts'), 2)

    def test_v6_changed_text(self):
        revision, brief = self.prepare_pair()
        target = self.freeze(self.edit(revision, {'op': 'replace', 'chapter': 'C1', 'at': 1, 'text': 'B 改'}))
        old = brief['selection']['sentences'][1]
        new = target['structure']['chapters'][0]['sentences'][1]
        self.assertEqual(new, {'key': old['key'], 'text': 'B 改'})
        receipt = self.submit(brief, 'rewritten', pcm_wave(800))
        self.assert_declined(self.adopt(receipt, target), receipt)
        self.assertEqual(self.count('adopted_spans'), 0)

    def test_v6_reordered(self):
        revision, brief = self.prepare_pair()
        target = self.freeze(self.edit(revision, {'op': 'move', 'chapter': 'C1', 'start': 1, 'end': 2, 'to_chapter': 'C1', 'at': 0}))
        self.assertEqual(target['structure']['chapters'][0]['sentences'], brief['selection']['sentences'][::-1])
        receipt = self.submit(brief, 'reordered', pcm_wave(800))
        self.assert_declined(self.adopt(receipt, target), receipt)
        self.assertEqual(self.count('adopted_spans'), 0)

    def test_v6_invalid_review_input(self):
        _, fixed = self.prepare()
        brief = self.issue(fixed, 'C1', 0, 1)
        receipt = self.submit(brief, 'valid', pcm_wave(800))
        for receipt_id, target in [('absent', fixed['frozen_id']), ('valid', 600)]:
            with self.subTest(receipt=receipt_id, fixed_id=target):
                self.error(404, 'not_found', 'POST', '/adopt', {'receipt_id': receipt_id, 'frozen_id': target, 'passed': True})
        self.error(400, 'invalid_request', 'POST', '/adopt', {
            'receipt_id': receipt['receipt_id'], 'frozen_id': fixed['frozen_id'], 'passed': 1,
        })
        self.assertEqual(self.count('auditions'), 0)
        self.assertEqual(self.count('decisions'), 0)
        self.assertEqual(self.count('adopted_spans'), 0)
        self.assertEqual(self.client.get('/receipts/valid'), dict(receipt, decisions=[]))

    def test_failed_audition_keeps_original_and_decision(self):
        _, fixed = self.prepare()
        brief = self.issue(fixed, 'C1', 0, 1)
        original = pcm_wave(800)
        receipt = self.submit(brief, 'noisy', original)
        rejected = self.adopt(receipt, fixed, passed=False)
        self.assert_declined(rejected, receipt, 'audition_failed')
        self.assertEqual(self.original_bytes(receipt), original)
        self.assertEqual(self.count('auditions'), 1)
        self.assertEqual(self.count('adopted_spans'), 0)
