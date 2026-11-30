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


def expect_error(client, status, method, path, payload=None):
    try:
        client.request(method, path, payload)
    except HTTPError as error:
        with error as response:
            body = json.load(response)
            assert response.code == status, (path, body)
            return body
    raise AssertionError(f"Expected HTTP {status} for {method} {path}")


def probe_v1(client, frozen_id, release, tracks):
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


def open_listen(client, release):
    listen = client.post("/listens", {"release_id": release["release_id"], "chapter_id": "C1"})
    assert listen == {"listen_id": listen["listen_id"], "cursor": 0}, listen
    return listen["listen_id"]


def offer_span(client, listen_id, track):
    offer = client.post(f"/listens/{listen_id}/offer", {})
    assert (offer["decision_id"], offer["start"], offer["end"]) == (
        track["decision_id"], track["start"], track["end"]), offer
    return offer


def take_offer(client, listen_id, offer, track):
    taken = client.post(f"/listens/{listen_id}/take", {"offer_id": offer["offer_id"]})
    assert taken == {
        "offer_id": offer["offer_id"], "decision_id": track["decision_id"],
        "recording_id": track["recording_id"], "start": track["start"], "end": track["end"],
        "audio_base64": track["audio_base64"],
    }, taken
    return taken


def probe_listen_switch(client, release, tracks):
    listen_id = open_listen(client, release)
    view = client.get(f"/listens/{listen_id}")
    policy = view["policy"]
    assert policy in ("replace_offer", "keep_offer"), view
    assert (view["release_id"], view["chapter_id"], view["cursor"]) == (release["release_id"], "C1", 0)
    assert (view["switch_id"], view["offer"], view["takes"]) == (None, None, []), view
    pending = offer_span(client, listen_id, tracks["old-a"])
    assert client.post(f"/listens/{listen_id}/offer", {}) == pending
    switched = client.post(f"/listens/{listen_id}/switch", {
        "adoption_ids": [tracks["new-ab"]["decision_id"], tracks["new-b"]["decision_id"]],
    })
    assert switched == {"switch_id": switched["switch_id"], "policy": policy, "cursor": 0}, switched
    if policy == "replace_offer":
        stopped = expect_error(client, 409, "POST", f"/listens/{listen_id}/take",
                               {"offer_id": pending["offer_id"]})
        assert stopped["error"] == "offer_inactive", stopped
        fresh = offer_span(client, listen_id, tracks["new-ab"])
        taken = take_offer(client, listen_id, fresh, tracks["new-ab"])
        expected_takes = 1
    else:
        taken = take_offer(client, listen_id, pending, tracks["old-a"])
        fresh = offer_span(client, listen_id, tracks["new-b"])
        take_offer(client, listen_id, fresh, tracks["new-b"])
        expected_takes = 2
    replayed = client.post(f"/listens/{listen_id}/take", {"offer_id": taken["offer_id"]})
    assert replayed == taken, replayed
    assert client.post(f"/listens/{listen_id}/offer", {}) == {"status": "complete"}
    view = client.get(f"/listens/{listen_id}")
    assert view["cursor"] == 2 and view["switch_id"] == switched["switch_id"], view
    assert len(view["takes"]) == expected_takes, view
    return {"listen_id": listen_id, "policy": policy, "switch_id": switched["switch_id"],
            "takes": view["takes"], "view": view}


def probe_failed_switch(client, release, tracks):
    listen_id = open_listen(client, release)
    pending = offer_span(client, listen_id, tracks["old-a"])
    take_offer(client, listen_id, pending, tracks["old-a"])
    denied = expect_error(client, 409, "POST", f"/listens/{listen_id}/switch",
                          {"adoption_ids": [tracks["new-ab"]["decision_id"]]})
    assert denied["error"] == "no_feasible_tail", denied
    view = client.get(f"/listens/{listen_id}")
    assert view["switch_id"] is None and view["cursor"] == 1, view
    continuation = offer_span(client, listen_id, tracks["old-b"])
    dropped = client.post(f"/listens/{listen_id}/drop", {"offer_id": continuation["offer_id"]})
    assert dropped == {"offer_id": continuation["offer_id"], "cursor": 1}, dropped
    invalid = expect_error(client, 422, "POST", f"/listens/{listen_id}/switch", {"adoption_ids": [9999]})
    assert invalid["error"] == "invalid_adoption", invalid
    switched = client.post(f"/listens/{listen_id}/switch",
                           {"adoption_ids": [tracks["new-b"]["decision_id"]]})
    assert switched["cursor"] == 1, switched
    fresh = offer_span(client, listen_id, tracks["new-b"])
    take_offer(client, listen_id, fresh, tracks["new-b"])
    assert client.post(f"/listens/{listen_id}/offer", {}) == {"status": "complete"}
    repeated = expect_error(client, 409, "POST", f"/listens/{listen_id}/switch",
                            {"adoption_ids": [tracks["new-ab"]["decision_id"]]})
    assert repeated["error"] == "already_switched", repeated
    return {"listen_id": listen_id, "switch_id": switched["switch_id"],
            "failed_switch": denied["error"]}


def probe_switch_before_offer(client, release, tracks):
    listen_id = open_listen(client, release)
    switched = client.post(f"/listens/{listen_id}/switch", {
        "adoption_ids": [tracks["old-a"]["decision_id"], tracks["new-ab"]["decision_id"]],
    })
    assert switched["cursor"] == 0, switched
    fresh = offer_span(client, listen_id, tracks["new-ab"])
    take_offer(client, listen_id, fresh, tracks["new-ab"])
    assert client.post(f"/listens/{listen_id}/offer", {}) == {"status": "complete"}
    return {"listen_id": listen_id, "switch_id": switched["switch_id"]}


def probe_reopen(client, listen_id, tracks, expect):
    view = client.get(f"/listens/{listen_id}")
    assert view == expect["view"], view
    by_recording = {track["recording_id"]: track for track in tracks.values()}
    first_take = expect["takes"][0]
    replay = client.post(f"/listens/{listen_id}/take", {"offer_id": first_take["offer_id"]})
    assert replay["recording_id"] == first_take["recording_id"], replay
    assert replay["audio_base64"] == by_recording[first_take["recording_id"]]["audio_base64"], replay
    return {"listen_id": listen_id, "cursor": view["cursor"], "replays": len(expect["takes"])}


def probe_resume(client, release, tracks):
    listen_id = open_listen(client, release)
    pending = offer_span(client, listen_id, tracks["old-a"])
    take_offer(client, listen_id, pending, tracks["old-a"])
    return listen_id


def probe_resumed(client, listen_id, tracks):
    view = client.get(f"/listens/{listen_id}")
    assert view["cursor"] == 1 and len(view["takes"]) == 1, view
    continuation = offer_span(client, listen_id, tracks["old-b"])
    take_offer(client, listen_id, continuation, tracks["old-b"])
    assert client.post(f"/listens/{listen_id}/offer", {}) == {"status": "complete"}
    return {"listen_id": listen_id, "cursor": client.get(f"/listens/{listen_id}")["cursor"]}


def main():
    with TemporaryDirectory(prefix="guide-listen-example-") as directory:
        database = Path(directory) / "workbench.sqlite3"
        with local_workbench(database) as client:
            frozen_id, release, tracks = prepare(client)
            ordinary = probe_v1(client, frozen_id, release, tracks)
            switched = probe_listen_switch(client, release, tracks)
            failed = probe_failed_switch(client, release, tracks)
            early = probe_switch_before_offer(client, release, tracks)
            resumed_id = probe_resume(client, release, tracks)
        with local_workbench(database) as client:
            replayed = probe_reopen(client, switched["listen_id"], tracks, switched)
            resumed = probe_resumed(client, resumed_id, tracks)
    print(json.dumps({
        "ordinary": ordinary,
        "listen_switch": {key: switched[key] for key in ("listen_id", "policy", "switch_id", "takes")},
        "failed_switch": failed,
        "switch_before_offer": early,
        "reopened": replayed,
        "resumed": resumed,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
