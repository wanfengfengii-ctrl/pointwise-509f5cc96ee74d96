from samples.demo import pcm_wave
from samples.listen_fixture import prepare
from tests.support import WorkbenchTest


class ListenTests(WorkbenchTest):
    def setUp(self):
        super().setUp()
        self.frozen_id, self.release_doc, self.tracks = prepare(self.client)
        self.release_id = self.release_doc['release_id']

    def open(self, chapter='C1'):
        return self.client.post('/listens', {'release_id': self.release_id, 'chapter_id': chapter})

    def offer(self, listen_id):
        return self.client.post(f'/listens/{listen_id}/offer', {})

    def take(self, listen_id, offer_id):
        return self.client.post(f'/listens/{listen_id}/take', {'offer_id': offer_id})

    def drop(self, listen_id, offer_id):
        return self.client.post(f'/listens/{listen_id}/drop', {'offer_id': offer_id})

    def switch(self, listen_id, names):
        return self.client.post(f'/listens/{listen_id}/switch', {
            'adoption_ids': [self.tracks[name]['decision_id'] for name in names],
        })

    def view(self, listen_id):
        return self.client.get(f'/listens/{listen_id}')

    def track(self, name):
        return self.tracks[name]

    def test_open_listen_unknown_release_or_chapter(self):
        self.error(404, 'release_not_found', 'POST', '/listens', {'release_id': 999, 'chapter_id': 'C1'})
        self.error(404, 'not_found', 'POST', '/listens', {'release_id': self.release_id, 'chapter_id': 'C9'})
        self.error(400, 'invalid_request', 'POST', '/listens', {'release_id': self.release_id})
        self.error(400, 'invalid_request', 'POST', '/listens', {'release_id': 'x', 'chapter_id': 'C1'})

    def test_offer_take_replay_and_complete(self):
        listen = self.open()
        listen_id = listen['listen_id']
        self.assertEqual(listen, {'listen_id': listen_id, 'cursor': 0})
        first = self.offer(listen_id)
        self.assertEqual(first, {
            'offer_id': first['offer_id'], 'decision_id': self.track('old-a')['decision_id'],
            'start': 0, 'end': 1,
        })
        self.assertEqual(self.offer(listen_id), first)
        self.assertEqual(self.view(listen_id)['offer'], first)
        taken = self.take(listen_id, first['offer_id'])
        self.assertEqual(taken, {
            'offer_id': first['offer_id'], 'decision_id': self.track('old-a')['decision_id'],
            'recording_id': self.track('old-a')['recording_id'], 'start': 0, 'end': 1,
            'audio_base64': self.track('old-a')['audio_base64'],
        })
        self.assertEqual(self.take(listen_id, first['offer_id']), taken)
        view = self.view(listen_id)
        self.assertEqual(view['cursor'], 1)
        self.assertEqual(view['offer'], None)
        self.assertEqual(view['takes'], [
            {key: taken[key] for key in ('offer_id', 'decision_id', 'recording_id', 'start', 'end')},
        ])
        second = self.offer(listen_id)
        self.assertEqual((second['decision_id'], second['start'], second['end']),
                         (self.track('old-b')['decision_id'], 1, 2))
        self.assertNotEqual(second['offer_id'], first['offer_id'])
        self.take(listen_id, second['offer_id'])
        self.assertEqual(self.view(listen_id)['cursor'], 2)
        self.assertEqual(self.offer(listen_id), {'status': 'complete'})
        self.assertEqual(self.view(listen_id)['offer'], None)

    def test_drop_keeps_cursor_and_retires_offer(self):
        listen_id = self.open()['listen_id']
        first = self.offer(listen_id)
        dropped = self.drop(listen_id, first['offer_id'])
        self.assertEqual(dropped, {'offer_id': first['offer_id'], 'cursor': 0})
        self.assertEqual(self.view(listen_id)['cursor'], 0)
        self.assertEqual(self.view(listen_id)['offer'], None)
        self.error(409, 'offer_inactive', 'POST', f'/listens/{listen_id}/take', {'offer_id': first['offer_id']})
        self.error(409, 'offer_inactive', 'POST', f'/listens/{listen_id}/drop', {'offer_id': first['offer_id']})
        second = self.offer(listen_id)
        self.assertNotEqual(second['offer_id'], first['offer_id'])
        self.assertEqual((second['start'], second['end']), (0, 1))
        taken = self.take(listen_id, second['offer_id'])
        self.assertEqual(taken['recording_id'], self.track('old-a')['recording_id'])
        self.error(409, 'offer_inactive', 'POST', f'/listens/{listen_id}/drop', {'offer_id': second['offer_id']})

    def test_offer_scope_and_unknown_listen(self):
        first_listen = self.open()['listen_id']
        second_listen = self.open()['listen_id']
        offer = self.offer(first_listen)
        self.error(404, 'offer_not_found', 'POST', f'/listens/{second_listen}/take', {'offer_id': offer['offer_id']})
        self.error(404, 'offer_not_found', 'POST', f'/listens/{second_listen}/drop', {'offer_id': offer['offer_id']})
        self.error(404, 'offer_not_found', 'POST', f'/listens/{first_listen}/take', {'offer_id': 9999})
        self.error(404, 'listen_not_found', 'GET', '/listens/9999')
        self.error(404, 'listen_not_found', 'POST', '/listens/9999/offer', {})
        self.error(404, 'listen_not_found', 'POST', '/listens/9999/switch', {'adoption_ids': []})
        self.assertEqual(self.take(first_listen, offer['offer_id'])['recording_id'],
                         self.track('old-a')['recording_id'])

    def test_switch_replace_offer_stops_pending_offer(self):
        listen_id = self.open()['listen_id']
        old = self.offer(listen_id)
        self.assertEqual(old['decision_id'], self.track('old-a')['decision_id'])
        switched = self.switch(listen_id, ['new-ab', 'new-b'])
        self.assertEqual(switched, {'switch_id': switched['switch_id'], 'policy': 'replace_offer', 'cursor': 0})
        self.error(409, 'offer_inactive', 'POST', f'/listens/{listen_id}/take', {'offer_id': old['offer_id']})
        self.error(409, 'offer_inactive', 'POST', f'/listens/{listen_id}/drop', {'offer_id': old['offer_id']})
        view = self.view(listen_id)
        self.assertEqual(view['switch_id'], switched['switch_id'])
        self.assertEqual(view['policy'], 'replace_offer')
        self.assertEqual(view['offer'], None)
        fresh = self.offer(listen_id)
        self.assertEqual((fresh['decision_id'], fresh['start'], fresh['end']),
                         (self.track('new-ab')['decision_id'], 0, 2))
        taken = self.take(listen_id, fresh['offer_id'])
        self.assertEqual(taken['recording_id'], self.track('new-ab')['recording_id'])
        self.assertEqual(taken['audio_base64'], self.track('new-ab')['audio_base64'])
        self.assertEqual(self.view(listen_id)['cursor'], 2)
        self.assertEqual(self.offer(listen_id), {'status': 'complete'})
        self.error(409, 'already_switched', 'POST', f'/listens/{listen_id}/switch',
                   {'adoption_ids': [self.track('new-b')['decision_id']]})

    def test_switch_with_only_new_ab_pending_old_a(self):
        listen_id = self.open()['listen_id']
        self.offer(listen_id)
        switched = self.switch(listen_id, ['new-ab'])
        self.assertEqual(switched['cursor'], 0)
        fresh = self.offer(listen_id)
        self.assertEqual(fresh['decision_id'], self.track('new-ab')['decision_id'])
        self.take(listen_id, fresh['offer_id'])
        self.assertEqual(self.offer(listen_id), {'status': 'complete'})

    def test_switch_rejected_when_tail_missing_after_old_a_taken(self):
        listen_id = self.open()['listen_id']
        old = self.offer(listen_id)
        self.take(listen_id, old['offer_id'])
        self.error(409, 'no_feasible_tail', 'POST', f'/listens/{listen_id}/switch',
                   {'adoption_ids': [self.track('new-ab')['decision_id']]})
        view = self.view(listen_id)
        self.assertEqual(view['switch_id'], None)
        self.assertEqual(view['cursor'], 1)
        continuation = self.offer(listen_id)
        self.assertEqual((continuation['decision_id'], continuation['start'], continuation['end']),
                         (self.track('old-b')['decision_id'], 1, 2))
        switched = self.switch(listen_id, ['new-b'])
        self.assertEqual(switched['cursor'], 1)
        fresh = self.offer(listen_id)
        self.assertEqual((fresh['decision_id'], fresh['start'], fresh['end']),
                         (self.track('new-b')['decision_id'], 1, 2))
        self.error(409, 'offer_inactive', 'POST', f'/listens/{listen_id}/take',
                   {'offer_id': continuation['offer_id']})
        taken = self.take(listen_id, fresh['offer_id'])
        self.assertEqual(taken['audio_base64'], self.track('new-b')['audio_base64'])
        self.assertEqual(self.offer(listen_id), {'status': 'complete'})

    def test_switch_without_pending_offer_picks_completing_candidate(self):
        listen_id = self.open()['listen_id']
        switched = self.switch(listen_id, ['old-a', 'new-ab'])
        self.assertEqual(switched['cursor'], 0)
        fresh = self.offer(listen_id)
        self.assertEqual((fresh['decision_id'], fresh['start'], fresh['end']),
                         (self.track('new-ab')['decision_id'], 0, 2))
        self.take(listen_id, fresh['offer_id'])
        self.assertEqual(self.offer(listen_id), {'status': 'complete'})

    def test_switch_rejects_invalid_candidates(self):
        listen_id = self.open()['listen_id']
        rejected = self.client.post('/adopt', {
            'receipt_id': 'new-b', 'frozen_id': self.frozen_id, 'passed': False,
        })
        self.assertEqual(rejected['status'], 'rejected')
        for adoption_ids in (
            [9999],
            [rejected['decision_id']],
            [self.track('new-ab')['decision_id'], self.track('new-ab')['decision_id']],
        ):
            self.error(422, 'invalid_adoption', 'POST', f'/listens/{listen_id}/switch',
                       {'adoption_ids': adoption_ids})
        self.assertEqual(self.view(listen_id)['switch_id'], None)

    def test_switch_rejects_foreign_chapter_and_frozen(self):
        revision, fixed = self.prepare(chapters=[('C1', ['甲', '乙']), ('C2', ['丙'])], draft_id='other')
        _, wrong_chapter = self.reading(fixed, 'C2', 0, 1, 'wrong-chapter', 800)
        _, whole = self.reading(fixed, 'C1', 0, 2, 'whole', 1600)
        released = self.client.post('/release', {
            'frozen_id': fixed['frozen_id'], 'chapters': ['C1'], 'adoption_ids': [whole['decision_id']],
        })
        _, wrong_frozen = self.reading(self.freeze(revision), 'C1', 0, 2, 'wrong-frozen', 1600)
        listen_id = self.client.post('/listens', {
            'release_id': released['release_id'], 'chapter_id': 'C1',
        })['listen_id']
        for decision in (wrong_chapter, wrong_frozen):
            self.error(422, 'invalid_adoption', 'POST', f'/listens/{listen_id}/switch',
                       {'adoption_ids': [decision['decision_id']]})
        self.assertEqual(self.view(listen_id)['switch_id'], None)

    def test_listen_state_survives_reopen(self):
        listen_id = self.open()['listen_id']
        old = self.offer(listen_id)
        taken = self.take(listen_id, old['offer_id'])
        self.switch(listen_id, ['new-b'])
        fresh = self.offer(listen_id)
        before = self.view(listen_id)
        self.reopen()
        self.assertEqual(self.view(listen_id), before)
        self.assertEqual(self.take(listen_id, old['offer_id']), taken)
        followup = self.take(listen_id, fresh['offer_id'])
        self.assertEqual(followup['audio_base64'], self.track('new-b')['audio_base64'])
        self.assertEqual(self.offer(listen_id), {'status': 'complete'})
        self.reopen()
        view = self.view(listen_id)
        self.assertEqual(view['cursor'], 2)
        self.assertEqual(len(view['takes']), 2)
        self.assertEqual(self.take(listen_id, fresh['offer_id']), followup)

    def test_empty_chapter_listen(self):
        _, fixed = self.prepare(chapters=[('C1', [])], draft_id='empty')
        released = self.client.post('/release', {
            'frozen_id': fixed['frozen_id'], 'chapters': ['C1'], 'adoption_ids': [],
        })
        listen_id = self.client.post('/listens', {
            'release_id': released['release_id'], 'chapter_id': 'C1',
        })['listen_id']
        self.assertEqual(self.offer(listen_id), {'status': 'complete'})
        switched = self.client.post(f'/listens/{listen_id}/switch', {'adoption_ids': []})
        self.assertEqual(switched['cursor'], 0)
        self.assertEqual(self.offer(listen_id), {'status': 'complete'})

    def test_ordinary_release_and_audio_still_work(self):
        saved = self.client.get(f"/releases/{self.release_id}")
        self.assertEqual(saved, self.release_doc)
        for clip in saved['chapters'][0]['clips']:
            audio = self.client.get(clip['audio_path'])
            self.assertEqual(audio['media_type'], 'audio/wav')
        self.assertEqual(pcm_wave(800, sample=64) is not None, True)
