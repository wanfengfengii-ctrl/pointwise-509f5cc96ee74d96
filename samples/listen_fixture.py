import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

from samples.demo import freeze_payload, issue_payload, local_workbench, pcm_wave, submission_payload


def prepare(client):
    revision = client.post("/drafts", {
        "draft_id": "listen-example",
        "edits": [{"op": "add_chapter", "chapter": "C1", "at": 0,
                   "title": "旧渡口", "texts": ["请看石阶。", "向前是渡牌。"]}],
    })
    frozen_id = client.post("/freeze", freeze_payload(revision))["frozen_id"]
    tracks = {}
    for name, start, end, frames, sample in (
        ("old-a", 0, 1, 800, 64),
        ("old-b", 1, 2, 960, 96),
        ("new-ab", 0, 2, 1840, 128),
        ("new-b", 1, 2, 1120, 160),
    ):
        brief = client.post("/issue", issue_payload(frozen_id, "C1", start, end))
        payload = submission_payload(brief["brief_id"], name, pcm_wave(frames, sample=sample))
        receipt = client.post("/submit", payload)
        adopted = client.post("/adopt", {
            "receipt_id": name, "frozen_id": frozen_id, "passed": True,
        })
        assert adopted["status"] == "adopted", adopted
        coverage = adopted["coverage"]
        assert (coverage["frozen_id"], coverage["chapter_id"], coverage["start"], coverage["end"]) == (
            frozen_id, "C1", start, end,
        ), adopted
        tracks[name] = {
            "decision_id": adopted["decision_id"], "recording_id": receipt["recording_id"],
            "start": start, "end": end, "audio_base64": payload["audio_base64"],
        }
    release = publish(client, frozen_id, tracks, ["old-a", "old-b"])
    return frozen_id, release, tracks


def publish(client, frozen_id, tracks, names):
    return client.post("/release", {
        "frozen_id": frozen_id, "chapters": ["C1"],
        "adoption_ids": [tracks[name]["decision_id"] for name in names],
    })


def verify_release(client, release, tracks, names):
    release_id = release["release_id"]
    saved = client.get(f"/releases/{release_id}")
    assert saved == release, saved
    clips = saved["chapters"][0]["clips"]
    assert len(clips) == len(names), clips
    for clip, name in zip(clips, names, strict=True):
        expected = tracks[name]
        for key in ("decision_id", "recording_id", "start", "end"):
            assert clip[key] == expected[key], (clip, expected)
        original = client.get(clip["audio_path"])
        assert original["recording_id"] == expected["recording_id"], original
        assert original["audio_base64"] == expected["audio_base64"], original["recording_id"]
    return [[clip["start"], clip["end"]] for clip in clips]


def probe_v1(client):
    frozen_id, release, tracks = prepare(client)
    denied = {}
    for case, names, message in (
        ("overlap", ["new-ab", "new-b"], "Overlapping narration"),
        ("tail_only", ["new-b"], "Missing narration at sentence 0"),
    ):
        try:
            publish(client, frozen_id, tracks, names)
        except HTTPError as error:
            with error as response:
                body = json.load(response)
                assert (response.code, body["error"]) == (422, "invalid_coverage"), body
                assert message in body["message"], body
                denied[case] = response.code
        else:
            raise AssertionError(f"Ordinary release unexpectedly accepted {case}")
    whole = publish(client, frozen_id, tracks, ["new-ab"])
    return {
        "ordinary_release_rejections": denied,
        "old_spans": verify_release(client, release, tracks, ["old-a", "old-b"]),
        "whole_ab_spans": verify_release(client, whole, tracks, ["new-ab"]),
    }


def main():
    with TemporaryDirectory(prefix="guide-listen-example-") as directory:
        with local_workbench(Path(directory) / "workbench.sqlite3") as client:
            result = probe_v1(client)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
