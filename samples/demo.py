import base64
from contextlib import contextmanager
from io import BytesIO
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import ProxyHandler, Request, build_opener
import wave

from app.guide.delivery import workbench_server


class WorkbenchClient:
    def __init__(self, url):
        self.url = url
        self.opener = build_opener(ProxyHandler({}))

    def request(self, method, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode('utf-8')
        request = Request(self.url + path, data=data, method=method, headers={'Content-Type': 'application/json'})
        with self.opener.open(request, timeout=8) as response:
            return json.load(response)

    def get(self, path):
        return self.request('GET', path)

    def post(self, path, payload):
        return self.request('POST', path, payload)


@contextmanager
def local_workbench(database):
    with workbench_server(database, 0) as server:
        worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        worker.start()
        try:
            yield WorkbenchClient(f'http://127.0.0.1:{server.server_port}')
        finally:
            server.shutdown()
            worker.join()


def pcm_wave(frames, rate=8000, channels=1, sample=96):
    stream = BytesIO()
    frame = struct.pack('<h', sample) * channels
    with wave.open(stream, 'wb') as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(frame * frames)
    return stream.getvalue()


def issue_payload(frozen_id, chapter, start, end):
    return {
        'frozen_id': frozen_id,
        'start': {'chapter': chapter, 'index': start},
        'end': {'chapter': chapter, 'index': end},
    }


def freeze_payload(revision):
    return {'draft_id': revision['draft_id'], 'revision_id': revision['revision_id']}


def submission_payload(brief_id, receipt_id, data):
    return {
        'brief_id': brief_id,
        'receipt_id': receipt_id,
        'audio_base64': base64.b64encode(data).decode('ascii'),
    }


def run_demo(client, sample):
    draft_id = sample['draft_id']
    revision = client.post('/drafts', {'draft_id': draft_id, 'edits': sample['edits']})
    fixed = client.post('/freeze', freeze_payload(revision))
    briefs = [
        client.post('/issue', issue_payload(fixed['frozen_id'], track['chapter'], track['start'], track['end']))
        for track in sample['tracks']
    ]
    recut = client.post(f'/drafts/{draft_id}/revisions', {
        'parent_revision': revision['revision_id'], 'edits': sample['recut'],
    })
    target = client.post('/freeze', freeze_payload(recut))
    receipts = []
    decisions = []
    originals = {}
    for brief, track in zip(briefs, sample['tracks'], strict=True):
        data = pcm_wave(track['frames'], sample['rate'])
        receipt = client.post('/submit', submission_payload(brief['brief_id'], track['receipt_id'], data))
        receipts.append(receipt)
        originals[receipt['recording_id']] = data
        decision = client.post('/adopt', {'receipt_id': receipt['receipt_id'], 'frozen_id': target['frozen_id'], 'passed': True})
        assert decision['status'] == 'adopted', decision
        decisions.append(decision['decision_id'])

    released = client.post('/release', {
        'frozen_id': target['frozen_id'], 'chapters': ['C2', 'C1'], 'adoption_ids': decisions[::-1],
    })
    history = client.get(f"/releases/{released['release_id']}")
    assert history == released
    assert history['revision_id'] == recut['revision_id']
    for chapter in history['chapters']:
        for clip in chapter['clips']:
            claimed = client.get(clip['audio_path'])
            assert base64.b64decode(claimed['audio_base64']) == originals[clip['recording_id']]
    downstream = [
        [chapter['chapter_id'], [clip['start_ms'] for clip in chapter['clips']], chapter['duration_ms']]
        for chapter in history['chapters']
    ]
    durations = [receipt['duration_ms'] for receipt in receipts]
    expected_durations = [400, 650, 100]
    expected_timeline = [['C1', [0, 400], 1050], ['C2', [0], 100]]
    assert durations == expected_durations and downstream == expected_timeline, (durations, downstream)
    return {
        'case_id': 'v7.chapter_reset',
        'input': {'sample_rate': sample['rate'], 'frames': [track['frames'] for track in sample['tracks']], 'chapter_request': ['C2', 'C1'], 'adoption_request': decisions[::-1]},
        'expected': expected_durations,
        'actual': durations,
        'downstream_expected': expected_timeline,
        'downstream_actual': downstream,
        'code_paths': ['app/intake/media.py', 'app/intake/duration.py', 'app/guide/playlist.py', 'app/guide/timing.py', 'app/guide/history.py'],
        'oracle': '8000 Hz means eight frames per millisecond. 3200, 5200 and 800 frames yield 400, 650 and 100 ms. C1 sums to 1050 ms; C2 starts at zero.',
    }


def main():
    sample = json.loads(Path(__file__).with_name('day.json').read_text(encoding='utf-8'))
    with TemporaryDirectory(prefix='guide-demo-') as directory:
        with local_workbench(Path(directory) / 'demo.sqlite3') as client:
            result = run_demo(client, sample)
    print('POINTWISE_SCENARIO ' + json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
