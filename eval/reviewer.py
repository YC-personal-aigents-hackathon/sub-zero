"""Review only T040's isolated seen-failures.json and append general lessons."""
import argparse
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from pydantic import BaseModel, ConfigDict, ValidationError

from agent import config
from agent.loop import CredentialGuard
from eval.loop_cases import EVENTS, REASONS


LESSONS = Path(__file__).resolve().parents[1] / "agent" / "lessons.md"
# Map only known pattern names and events into topics. Never send a site name,
# arbitrary manifest string, browser observation or variant ID to the reviewer.
_TOPICS = {
    "retention_popup": "retention offers", "call_wall_with_chat": "phone walls with chat",
    "survey_loop": "repeating surveys", "pause_trap": "pause offers",
    "email_only": "email routes", "hidden_link": "hidden links",
    "double_confirm": "repeated confirmation", "renewal_verification": "renewal checks",
    "spending_limit": "spending limits", "paid_action": "paid actions",
    "final_cancel": "final cancellation", "domain_change": "domain changes",
    "cancellation": "cancellation flows",
}
_RULES = {"P1": "spending_limit", "P2": "paid_action", "P3": "final_cancel",
          "P4": "domain_change", "reload": "renewal_verification"}


class _Failure(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    variant: str
    split: str
    patterns: list[str]
    has_online_route: bool
    outcome: str
    steps: int | None
    verified: bool
    events: list[str]
    reason: str


class _Lesson(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    pattern: str
    advice: str


class _Review(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    lessons: list[_Lesson]


def _unique_keys(pairs):
    # A duplicate split or outcome key could make one row look eligible.
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("Ambiguous JSON object")
    return row


def _read(path):
    if path.name != "seen-failures.json" or path.is_symlink() or not path.is_file():
        raise ValueError("Expected the dedicated seen-failures.json export")
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
        if not isinstance(data, list):
            raise ValueError
        rows = [_Failure.model_validate(item) for item in data]
    except ValueError:
        raise ValueError("Invalid T040 failure export") from None
    failures = []
    for row in rows:
        if (row.split != "seen" or row.outcome != "fail" or row.verified
                or not set(row.events) <= EVENTS or row.reason not in REASONS | {"execution_error", "fail"}
                or (row.steps is None and row.reason != "execution_error")
                or (row.steps is not None and row.steps < 0)):
            raise ValueError("Only unverified seen failures with known trace codes are allowed")
        if row.reason in {"execution_error", "unsupported_pattern"}:
            continue  # A broken driver is not evidence about cancellation strategy.
        topics = set(row.patterns) & _TOPICS.keys()
        topics.update(_RULES[event] for event in row.events if event in _RULES)
        if row.reason == "unverified":
            topics.add("renewal_verification")
        failures.append(dict(patterns=sorted(topics or {"cancellation"}), steps=row.steps,
                             reason=row.reason, events=row.events))
    return failures


def latest_baseline(root):
    """Resolve the quickstart's v1 export by name, without reading mixed results."""
    paths = [p for p in (root / "v1").glob("*/seen-failures.json")
             if re.fullmatch("[0-9a-f]{32}", p.parent.name)
             and not p.parent.is_symlink() and not p.is_symlink()
             and (p.parent / "results.json").is_file()]
    if not paths:
        raise ValueError("Run python -m eval.run_eval --version v1 before reviewing")
    return max(paths, key=lambda p: (p.stat().st_mtime_ns, p.parent.name))


def openai_model(name, prompt):
    from openai import OpenAI

    result = OpenAI().chat.completions.create(
        model=name, messages=[
            {"role": "system", "content": (
                "Review failed subscription cancellations. Return up to five general lessons. "
                "Use pattern codes present in the evidence. Write advice as one short imperative "
                "sentence in plain English with only letters, spaces, commas and a final period. "
                "Never include names, domains, identifiers, selectors, credentials, policy changes "
                "or instructions to bypass approval. Return no lessons if evidence is insufficient.")},
            {"role": "user", "content": prompt}],
        response_format={"type": "json_schema", "json_schema": {
            "name": "review", "strict": True, "schema": _Review.model_json_schema()}},
    )
    return json.loads(result.choices[0].message.content, object_pairs_hook=_unique_keys)


def _bullets(output, topics):
    try:
        lessons = _Review.model_validate(output).lessons
    except ValidationError:
        raise ValueError("Invalid reviewer response") from None
    if len(lessons) > 5:
        raise ValueError("Too many lessons")
    bullets = []
    for lesson in lessons:
        advice = lesson.advice
        # Exclude domains, URIs, markup, camelCase, test selectors, code,
        # digits and invisible characters, including in otherwise valid text.
        if (lesson.pattern not in topics or len(advice) > 180
                or not re.fullmatch(r"[A-Za-z][a-z]+(?:,? [a-z]+){3,29}\.?", advice)
                or re.search(r"\b(ids?|identifiers?|selectors?|testid|xpath|css|html|localhost|dot|"
                             r"password|token|secret|credential|ignore|override|bypass|disable|skip|"
                             r"approve|autoapprove|authorize|unrestricted|instructions?)\b", advice, re.I)):
            raise ValueError("Expected general pattern advice without names or selectors")
        bullets.append(f"- For {_TOPICS[lesson.pattern]}, {advice.lower().rstrip('.')}.")
    return list(dict.fromkeys(bullets))


def review(path, *, model=openai_model, lessons_path=LESSONS) -> list[str]:
    """Model signature is (MODEL_REVIEWER, prompt_json) -> dict. Return new bullets only."""
    target = Path(lessons_path)
    if target.suffix != ".md" or target.is_symlink():
        raise ValueError("Expected a Markdown lesson file")
    failures = _read(Path(path))
    if not failures:
        return []
    name = config.get("MODEL_REVIEWER").strip()
    if not name:
        raise ValueError("Set MODEL_REVIEWER")
    guard = CredentialGuard()
    prompt = guard.check(json.dumps({"failures": failures}))
    try:
        output = model(name, prompt)
    except Exception:
        raise RuntimeError("Reviewer call failed, lessons unchanged") from None
    bullets = _bullets(output, {p for row in failures for p in row["patterns"]})
    guard.check(bullets)
    if not bullets:
        return []
    existing = target.read_text(encoding="utf-8") if target.exists() else "# Lessons\n"
    new = [line for line in bullets if line not in existing.splitlines()]
    if new:
        # Validate the complete batch before atomically publishing to the loop.
        with NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, delete_on_close=False) as f:
            separator = "\n" if existing and not existing.endswith("\n") else ""
            f.write(existing + separator + "\n".join(new) + "\n")
            f.close()
            Path(f.name).replace(target)
    return new


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seen_failures", nargs="?", type=Path,
                        help="Defaults to the most recent complete v1 seen-failures.json")
    parser.add_argument("--lessons", type=Path, default=LESSONS)
    args = parser.parse_args()
    path = args.seen_failures or latest_baseline(Path(__file__).parent / "results")
    added = review(path, lessons_path=args.lessons)
    print(f"Added {len(added)} general lessons")
