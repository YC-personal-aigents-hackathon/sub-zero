"""T048. Finished runs expose replay links without waiting for a recording."""
from threading import Event

from tests.contract.test_api import chat, client_for
from tests.contract.test_request_trace import spans


def test_finished_run_saves_latest_recording_after_reply(tmp_path, monkeypatch, spans):
    client, store, h = client_for(tmp_path)
    factory = h.deps.browser_factory
    started, release, saved = Event(), Event(), Event()
    lookup = []
    original_update = store.update

    def browser_factory():
        browser = factory()
        index = len(h.browsers)

        def recording_url(*, wait_s):
            lookup.append((index, browser.closed, wait_s))
            started.set()
            if release.wait(timeout=5):
                return f"https://recording.test/session-{index}.mp4"

        browser.recording_url = recording_url
        return browser

    def update(table, values, **filters):
        rows = original_update(table, values, **filters)
        if table == "cancel_requests" and values.get("recording_url") and rows:
            saved.set()
        return rows

    monkeypatch.setattr(h.deps, "browser_factory", browser_factory)
    monkeypatch.setattr(store, "update", update)

    asked = chat(client, "Cancel IronGym").json()
    request_id = asked["request_id"]
    assert not started.is_set()

    try:
        approved = client.post("/approve", json={
            "approval_id": asked["pending_approval"]["id"], "decision": "approved", "channel": "web",
        })
        assert approved.status_code == 200 and approved.json()["pending_approval"] is None
        assert started.wait(timeout=2)
        index, closed, wait_s = lookup[0]
        assert index == 2 and closed and 0 < wait_s <= 20
        finished = client.get(f"/requests/{request_id}").json()
        assert finished["state"] == "done" and finished["outcome"] == "pass"
        assert finished["recording_url"] is None
    finally:
        release.set()

    assert saved.wait(timeout=2)
    finished = client.get(f"/requests/{request_id}").json()
    root, = [span for span in spans() if span.name == "cancel.request"]
    expected_trace = f"https://app.traceroot.ai/projects/demo-project/traces?traceId={root.context.trace_id:032x}"
    assert finished["trace_url"] == expected_trace
    assert finished["recording_url"] == "https://recording.test/session-2.mp4"
    assert len(lookup) == 1
