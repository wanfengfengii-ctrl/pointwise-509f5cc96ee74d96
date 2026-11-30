import struct

from samples.demo import pcm_wave, submission_payload
from tests.support import WorkbenchTest


class IntakeTests(WorkbenchTest):
    def test_v3_truncated_then_complete(self):
        _, fixed = self.prepare()
        brief = self.issue(fixed, 'C1', 0, 2)
        data = pcm_wave(3200)
        self.error(422, 'invalid_recording', 'POST', '/submit', submission_payload(brief['brief_id'], 'first', data[:-10]))
        self.error(404, 'not_found', 'GET', '/receipts/first')
        self.assertEqual(self.count('originals'), 0)
        receipt = self.submit(brief, 'first', data)
        self.assertEqual(receipt['duration_ms'], 400)
        self.assertEqual(self.original_bytes(receipt), data)
        self.assertEqual(self.count('receipts'), 1)
        self.assertEqual(self.count('originals'), 1)

    def test_v3_fractional_milliseconds(self):
        _, fixed = self.prepare()
        brief = self.issue(fixed, 'C1', 0, 1)
        data = pcm_wave(15, channels=2)
        self.error(422, 'invalid_recording', 'POST', '/submit', submission_payload(brief['brief_id'], 'fraction', data[:-4]))
        receipt = self.submit(brief, 'fraction', data)
        self.assertEqual(receipt['duration_ms'], 1)
        self.assertEqual(self.original_bytes(receipt), data)
        self.assertEqual(self.count('receipts'), 1)
        self.assertEqual(self.count('originals'), 1)
        self.assertEqual(self.submit(brief, 'sub-ms', pcm_wave(1))['duration_ms'], 0)

    def test_v3_rejects_inconsistent_frame_width_and_empty_recording(self):
        _, fixed = self.prepare()
        brief = self.issue(fixed, 'C1', 0, 1)
        inconsistent = bytearray(pcm_wave(10, channels=2))
        struct.pack_into('<H', inconsistent, 32, 2)
        partial = bytearray(pcm_wave(10)[:-1])
        struct.pack_into('<I', partial, 4, len(partial) - 8)
        struct.pack_into('<I', partial, 40, 19)
        for data in (pcm_wave(0), bytes(inconsistent), bytes(partial), b''):
            with self.subTest(length=len(data)):
                self.error(422, 'invalid_recording', 'POST', '/submit', submission_payload(brief['brief_id'], 'none', data))
        self.assertEqual(self.count('receipts'), 0)
        self.assertEqual(self.count('originals'), 0)

    def test_v4_same_number_replay_and_conflict(self):
        _, fixed = self.prepare()
        brief = self.issue(fixed, 'C1', 0, 2)
        data = pcm_wave(100)
        receipt = self.submit(brief, 'taken', data)
        self.assertEqual(self.submit(brief, 'taken', data), receipt)
        self.error(409, 'receipt_conflict', 'POST', '/submit', submission_payload(brief['brief_id'], 'taken', pcm_wave(100, sample=97)))
        self.assertEqual(self.client.get('/receipts/taken'), dict(receipt, decisions=[]))
        self.assertEqual(self.original_bytes(receipt), data)
        self.assertEqual(self.count('originals'), 1)

    def test_v4_same_audio_different_brief(self):
        _, fixed = self.prepare()
        one = self.issue(fixed, 'C1', 0, 2)
        two = self.issue(fixed, 'C1', 2, 4)
        data = pcm_wave(100)
        receipt = self.submit(one, 'owner', data)
        self.assertEqual(self.submit(one, 'owner', data), receipt)
        self.error(409, 'receipt_conflict', 'POST', '/submit', submission_payload(two['brief_id'], 'owner', data))
        self.assertEqual(self.client.get('/receipts/owner')['brief_id'], one['brief_id'])
        self.assertEqual(self.count('receipts'), 1)
        self.assertEqual(self.count('originals'), 1)

    def test_v4_after_cancellation(self):
        _, fixed = self.prepare()
        live = self.issue(fixed, 'C1', 0, 1)
        pending = self.issue(fixed, 'C2', 0, 1)
        data = pcm_wave(100)
        receipt = self.submit(live, 'existing', data)
        for brief in (live, pending):
            path = f"/briefs/{brief['brief_id']}/cancel"
            cancelled = self.client.post(path, {})
            self.assertEqual(cancelled, dict(brief, cancelled=True))
            self.assertEqual(self.client.post(path, {}), cancelled)
            self.error(409, 'brief_cancelled', 'POST', '/submit', submission_payload(brief['brief_id'], f"new-{brief['brief_id']}", data))
        self.assertEqual(self.submit(live, 'existing', data), receipt)
        self.assertEqual(self.original_bytes(receipt), data)
        self.assertEqual(self.count('receipts'), 1)
        self.assertEqual(self.count('originals'), 1)
