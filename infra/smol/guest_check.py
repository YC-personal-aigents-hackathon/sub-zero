"""Runs INSIDE the smol machine (copied in by spike.py). Prints one JSON line per check.

Never prints secret values: keys are read from the environment only.
"""
import json
import os
import sys
import urllib.request

MOCK_URL = os.environ.get("SPIKE_MOCK_URL", "https://subzero-mocksites.onrender.com/irongym/")
BLOCKED_URL = os.environ.get("SPIKE_BLOCKED_URL", "https://example.com/")


def report(check, ok, **extra):
    print("RESULT " + json.dumps({"check": check, "ok": bool(ok), **extra}), flush=True)


def reach(url):
    """True if a TCP+TLS connection and any HTTP answer came back."""
    try:
        urllib.request.urlopen(url, timeout=10)
        return True, "200"
    except urllib.error.HTTPError as e:  # got an HTTP answer: host is reachable
        return True, str(e.code)
    except Exception as e:  # noqa: BLE001
        return False, type(e).__name__


def check_allowlist():
    ok_allowed, why_allowed = reach("https://api.notte.cc/health")
    report("allowlisted_host_reachable", ok_allowed, host="api.notte.cc", detail=why_allowed)
    reachable, why = reach(BLOCKED_URL)
    report("non_allowlisted_host_blocked", not reachable, url=BLOCKED_URL, detail=why)


def check_notte():
    from notte_sdk import NotteClient

    session = NotteClient().Session(solve_captchas=False, idle_timeout_minutes=5,
                                    max_duration_minutes=10)
    session.start()
    try:
        session.execute(type="goto", url=MOCK_URL)
        obs = session.observe()
        title = obs.metadata.title or ""
        report("notte_session_from_vm", "Iron" in title or "irongym" in obs.metadata.url,
               url=obs.metadata.url, title=title)
    finally:
        session.stop()
        report("notte_session_stopped", True)


def check_traceroot():
    import traceroot
    from traceroot import observe

    traceroot.initialize()

    @observe(name="smol_spike", metadata={"where": "smol_vm"}, tags=["smol", "spike"])
    def smol_spike():
        return traceroot.get_current_trace_id()

    trace_id = smol_spike()
    traceroot.flush()
    report("traceroot_span_emitted", bool(trace_id), span="smol_spike", trace_id=trace_id)


def main():
    which = sys.argv[1:] or ["allowlist", "notte", "traceroot"]
    for name in which:
        fn = {"allowlist": check_allowlist, "notte": check_notte, "traceroot": check_traceroot}[name]
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            # Provider exceptions can echo authorization headers or submitted credentials.
            report(name, False, error=type(e).__name__)


if __name__ == "__main__":
    main()
