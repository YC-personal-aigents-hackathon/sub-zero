"""Team tracker: tasks, owners, PRs, recent work. Stdlib only. Run: python scripts/tracker.py
Writes tracker/index.html and TRACKER.md. The PR monitor runs this after every merge (see pr-merger.md)."""
import html, json, re, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "specs/001-cancel-subscription-agent/tasks.md"
MEMORY = ROOT / "memory.md"


def sh(*cmd):
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def gh(*args):
    out = sh("gh", *args)
    return json.loads(out) if out.strip() else []


def parse_tasks():
    text = TASKS.read_text()
    tasks = {}
    for m in re.finditer(r"^- \[( |x|X)\] (T\d+)\s*(?:\[P\])?\s*(?:\[(US\d)\])?\s*(.+)$", text, re.M):
        tasks[m[2]] = {"id": m[2], "done": m[1] != " ", "story": m[3] or "", "text": re.sub(r"`", "", m[4])[:140]}
    owners, area = {}, {}
    for m in re.finditer(r"^\| `?([\w-]+)`? \| ([^|]+) \| ((?:T\d+\s*)+) \|$", text, re.M):
        area[m[1]] = m[2].strip()
        for t in m[3].split():
            owners[t] = m[1]
    for t in tasks.values():
        t["owner"] = owners.get(t["id"], "All")
    return tasks, area


def recent_memory(n=8):
    heads = re.findall(r"^### (\S+) \| ([^|]+) \| ([^|]+) \| (\w+)", MEMORY.read_text(), re.M)
    return heads[-n:][::-1]


def esc(s):
    return html.escape(str(s))


def build():
    tasks, area = parse_tasks()
    open_prs = gh("pr", "list", "--state", "open", "--json", "number,title,author,isDraft,mergeable,url,headRefName,labels")
    merged = gh("pr", "list", "--state", "merged", "--limit", "10", "--json", "number,title,author,mergedAt,url")
    in_review = {t for p in open_prs for t in re.findall(r"T\d{3}", p["title"])}
    for t in tasks.values():
        t["status"] = "done" if t["done"] else ("in review" if t["id"] in in_review else "todo")
    people = [p for p in area if p != "All"] + ["All"]
    total, done = len(tasks), sum(t["done"] for t in tasks.values())
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    mem = recent_memory()
    last_commit = sh("git", "log", "-1", "--format=%h %s").strip()

    # ---- markdown
    md = [f"# Team tracker\n\n_Updated {now} · main at `{last_commit}`_\n", f"**Overall: {done}/{total} tasks done ({done*100//max(total,1)}%)**\n",
          "| Owner | Area | Done | In review | To do |", "|---|---|---|---|---|"]
    for p in people:
        ts = [t for t in tasks.values() if t["owner"] == p]
        c = lambda s: sum(t["status"] == s for t in ts)
        md.append(f"| `{p}` | {area.get(p, '')} | {c('done')}/{len(ts)} | {c('in review')} | {c('todo')} |")
    md += ["", "## Open PRs", "", "| PR | Author | State | Title |", "|---|---|---|---|"]
    for p in open_prs:
        st = "draft" if p["isDraft"] else p["mergeable"].lower()
        md.append(f"| [#{p['number']}]({p['url']}) | `{p['author']['login']}` | {st} | {p['title']} |")
    md += ["", "## Recently merged", ""] + [f"- [#{p['number']}]({p['url']}) {p['title']} (`{p['author']['login']}`)" for p in merged]
    md += ["", "## Next up (not started)", ""]
    for p in people:
        todo = [t for t in tasks.values() if t["owner"] == p and t["status"] == "todo"][:4]
        if todo:
            md.append(f"- `{p}`: " + ", ".join(f"{t['id']}" for t in todo))
    (ROOT / "TRACKER.md").write_text("\n".join(md) + "\n")

    # ---- html
    badge = {"done": "#1a7f37", "in review": "#9a6700", "todo": "#656d76"}
    cards = []
    for p in people:
        ts = sorted((t for t in tasks.values() if t["owner"] == p), key=lambda t: t["id"])
        d = sum(t["done"] for t in ts)
        pct = d * 100 // max(len(ts), 1)
        mine = [x for x in open_prs if x["author"]["login"] == p]
        working = "".join(f'<li><a href="{esc(x["url"])}">#{x["number"]}</a> {esc(x["title"])} <i>({"draft" if x["isDraft"] else esc(x["mergeable"].lower())})</i></li>' for x in mine) or "<li class=m>no open PR</li>"
        rows = "".join(f'<tr><td>{t["id"]}</td><td>{esc(t["story"])}</td><td>{esc(t["text"])}</td><td><span class=b style="background:{badge[t["status"]]}">{t["status"]}</span></td></tr>' for t in ts)
        cards.append(f'<section><h2>{esc(p)} <small>{d}/{len(ts)}</small></h2><p class=m>{esc(area.get(p, ""))}</p>'
                     f'<div class=bar><i style="width:{pct}%"></i></div><h3>Working on</h3><ul>{working}</ul>'
                     f'<details><summary>{len(ts)} tasks</summary><table>{rows}</table></details></section>')
    prs = "".join(f'<tr><td><a href="{esc(p["url"])}">#{p["number"]}</a></td><td>{esc(p["author"]["login"])}</td><td>{"draft" if p["isDraft"] else esc(p["mergeable"].lower())}</td><td>{esc(p["title"])}</td></tr>' for p in open_prs) or "<tr><td colspan=4 class=m>none</td></tr>"
    mg = "".join(f'<li><a href="{esc(p["url"])}">#{p["number"]}</a> {esc(p["title"])} <span class=m>{esc(p["author"]["login"])}</span></li>' for p in merged)
    ml = "".join(f'<li><b>{esc(w.strip())}</b> {esc(t.strip())} <span class=b style="background:{"#cf222e" if s in ("BLOCKED",) else "#656d76"}">{esc(s)}</span> <span class=m>{esc(d)}</span></li>' for d, w, t, s in mem)
    page = f"""<!doctype html><meta charset=utf-8><meta http-equiv=refresh content=60><title>Subzero tracker</title>
<style>body{{font:14px system-ui;margin:0;background:#f6f8fa;color:#1f2328}}header{{padding:16px 24px;background:#1f2328;color:#fff}}
h1{{margin:0;font-size:20px}}main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:16px;padding:16px 24px}}
section{{background:#fff;border:1px solid #d0d7de;border-radius:8px;padding:14px}}h2{{margin:0 0 4px;font-size:16px}}h3{{font-size:12px;text-transform:uppercase;color:#656d76}}
small,.m{{color:#656d76}}ul{{padding-left:18px;margin:4px 0}}.bar{{height:8px;background:#eaeef2;border-radius:4px}}.bar i{{display:block;height:8px;background:#1a7f37;border-radius:4px}}
table{{border-collapse:collapse;width:100%;font-size:12px}}td{{border-top:1px solid #eaeef2;padding:4px}}.b{{color:#fff;border-radius:10px;padding:1px 8px;font-size:11px;white-space:nowrap}}
a{{color:#0969da}}.wide{{grid-column:1/-1}}</style>
<header><h1>Subzero team tracker</h1><div>{done}/{total} tasks done ({done*100//max(total,1)}%) · main at <code>{esc(last_commit)}</code> · updated {now}</div></header>
<main>{''.join(cards)}
<section class=wide><h2>Open PRs</h2><table><tr><td><b>PR</b></td><td><b>Author</b></td><td><b>State</b></td><td><b>Title</b></td></tr>{prs}</table></section>
<section><h2>Recently merged</h2><ul>{mg}</ul></section><section><h2>Latest build log</h2><ul>{ml}</ul></section></main>"""
    (ROOT / "tracker").mkdir(exist_ok=True)
    (ROOT / "tracker/index.html").write_text(page)
    print(f"tracker updated: {done}/{total} done, {len(open_prs)} open PRs")


if __name__ == "__main__":
    build()
