#!/usr/bin/env python3
"""Weekly review of published days -> markdown report (stdout).

The teaching loop (CLAUDE.md): a wrong or shaky resolve becomes a reviewed
fixture in test/expected/, never a new rule. This script finds the candidates;
it changes nothing. Deterministic, stdlib only.

Reports:
  1. confidence per day in the window, and the trend vs the previous window
  2. issues that recur across days (same text before the first ':' or "'")
  3. custom: movements across ALL published days, most frequent first
     (catalog candidates)
  4. competing rulings: the same construct resolved two ways in the window
  5. fixture candidates: lowest-confidence days not yet in test/expected/

Usage: review.py [--days 7] [--until YYYY-MM-DD]
"""
from __future__ import annotations
import argparse
import collections
import datetime as dt
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WOD = ROOT / "wod"
EXPECTED = ROOT / "test" / "expected"

# Known pairs of rulings that contradict each other. Add a pair when the
# nightly is seen flipping on a construct; remove it once a fixture settles it.
COMPETING = {
    "warm-up slash line": (
        re.compile(r"'/' lines? read as per-set rotation"),
        re.compile(r"'/' lines? kept as station with alternatives"),
    ),
}


def load_day(date: str) -> dict | None:
    p = WOD / f"{date}.json"
    return json.loads(p.read_text()) if p.exists() else None


def walk_ids(obj):
    if isinstance(obj, dict):
        v = obj.get("id")
        if isinstance(v, str):
            yield v
        for x in obj.values():
            yield from walk_ids(x)
    elif isinstance(obj, list):
        for x in obj:
            yield from walk_ids(x)


def issue_key(issue: str) -> str:
    head = re.split(r"[:'(]", issue, maxsplit=1)[0].strip()
    if not head:  # issue opens with a quoted line: key on the quote
        head = issue[:40]
    return re.sub(r"\s+", " ", head).strip().lower()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--until", default=dt.date.today().isoformat())
    a = ap.parse_args()

    until = dt.date.fromisoformat(a.until)
    start = until - dt.timedelta(days=a.days - 1)
    prev_start = start - dt.timedelta(days=a.days)
    index = json.loads((WOD / "index.json").read_text())
    fixtures = {p.stem for p in EXPECTED.glob("*.json")}

    def in_range(e, lo, hi):
        d = dt.date.fromisoformat(e["date"])
        return lo <= d <= hi

    window = [e for e in index if in_range(e, start, until)]
    prev = [e for e in index if in_range(e, prev_start, start - dt.timedelta(days=1))]
    days = {e["date"]: load_day(e["date"]) for e in window}

    def mean(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 2) if xs else None

    out = [f"# Resolver review {start} – {until}", ""]
    out.append(f"Fixtures in test/expected/: {len(fixtures)} "
               f"({', '.join(sorted(fixtures)) or 'none'})")
    out.append(f"Mean confidence: {mean(e['confidence'] for e in window)} "
               f"(previous {a.days} days: {mean(e['confidence'] for e in prev)})")
    out += ["", "## 1 · Days", "", "| date | confidence | resolved | issues |",
            "|---|---|---|---|"]
    for e in window:
        d = days[e["date"]] or {}
        iss = (d.get("resolver") or {}).get("issues", [])
        out.append(f"| {e['date']} | {e['confidence']} | "
                   f"{d.get('resolved', True)} | {len(iss)} |")

    rec = collections.defaultdict(set)
    for date, d in days.items():
        for i in ((d or {}).get("resolver") or {}).get("issues", []):
            rec[issue_key(i)].add(date)
    out += ["", "## 2 · Recurring issues (≥ 2 days)", ""]
    for k, ds in sorted(rec.items(), key=lambda kv: -len(kv[1])):
        if len(ds) >= 2:
            out.append(f"- **{k}** — {len(ds)} days ({', '.join(sorted(ds))})")

    customs = collections.Counter()
    for p in sorted(WOD.glob("20*.json")):
        d = json.loads(p.read_text())
        for i in set(walk_ids(d)):
            if i.startswith("custom:"):
                customs[i] += 1
    out += ["", "## 3 · custom: movements, all published days "
            "(catalog candidates)", ""]
    for i, n in customs.most_common(25):
        out.append(f"- {n}× `{i}`")

    out += ["", "## 4 · Competing rulings in the window", ""]
    found = False
    for name, (ra, rb) in COMPETING.items():
        da, db = set(), set()
        for date, d in days.items():
            for i in ((d or {}).get("resolver") or {}).get("issues", []):
                if ra.search(i):
                    da.add(date)
                if rb.search(i):
                    db.add(date)
        if da and db:
            found = True
            out.append(f"- **{name}**: ruling A on {', '.join(sorted(da))}; "
                       f"ruling B on {', '.join(sorted(db))}")
    if not found:
        out.append("- none")

    out += ["", "## 5 · Fixture candidates (lowest confidence, not yet fixtures)", ""]
    cands = sorted((e for e in window if e["date"] not in fixtures),
                   key=lambda e: e["confidence"])
    for e in cands[:3]:
        out.append(f"- {e['date']} — confidence {e['confidence']}")
    print("\n".join(out))


if __name__ == "__main__":
    main()
