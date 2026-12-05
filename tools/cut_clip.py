"""Cut a short clip from a recording, for the tests.

    python tools/cut_clip.py SOURCE START END OUT

Keeps the `post_event` records whose time since the recording's first
`post_event` lies in [START, END], with only the keys the mapping reads (no
handshake data, keys or peer address), and `t` rewritten as seconds since
START. Writes gzipped JSON lines to OUT, prints the record count and every
distinct string found in field values (only ship names should appear).
"""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

KEEP = ("kind", "eventKey", "eventMeaning", "registered", "size", "count", "instances")


def cut(source: Path, start: float, end: float) -> list[dict]:
    first = None
    out = []
    with open(source, encoding="utf8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if rec.get("kind") != "post_event":
                continue
            if first is None:
                first = rec["t"]
            rel = rec["t"] - first
            if rel < start or rel > end:
                continue
            clip = {"t": round(rel - start, 6)}
            clip.update({k: rec[k] for k in KEEP if k in rec})
            out.append(clip)
    return out


def strings_in(records: list[dict]) -> set[str]:
    return {f["value"] for r in records for inst in r.get("instances", [])
            for f in inst if isinstance(f.get("value"), str)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("source", type=Path)
    ap.add_argument("start", type=float)
    ap.add_argument("end", type=float)
    ap.add_argument("out", type=Path)
    a = ap.parse_args()
    records = cut(a.source, a.start, a.end)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(a.out, "wt", encoding="utf8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, separators=(",", ":")) + "\n")
    print(f"{a.out.name}: {len(records)} records")
    for s in sorted(strings_in(records)):
        print(f"  string: {s}")


if __name__ == "__main__":
    main()
