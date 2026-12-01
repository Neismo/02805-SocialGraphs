# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Week 3, last step: do the numbers typed into the page match what the scripts wrote?

Every number in docs/week3/index.html sits in an element with a data-k attribute:
  data-k="n:<key>"  -> docs/week3/data/network.json   headline[<key>]   (journeys.py)
  data-k="c:<key>"  -> docs/week3/data/closures.json  headline[<key>]   (closures.py)
  data-k="k:passed" / "k:total" -> docs/week3/data/checks.json          (checks.py + check_planner.py)

Run:  uv run scripts/week3/verify_page.py           report mismatches, exit 1 if any
      uv run scripts/week3/verify_page.py --write   copy the JSON values into the page
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "docs" / "week3"
PAGE = ROOT / "index.html"
SPAN = re.compile(r'(data-k="([nck]):([A-Za-z0-9_]+)"[^>]*>)([^<]*)(<)')


def values():
    net = json.loads((ROOT / "data" / "network.json").read_text())["headline"]
    clo = json.loads((ROOT / "data" / "closures.json").read_text())["headline"]
    checks = json.loads((ROOT / "data" / "checks.json").read_text())
    k = {"passed": str(sum(c["ok"] for c in checks)), "total": str(len(checks))}
    return {"n": net, "c": clo, "k": k}


def main():
    write = "--write" in sys.argv
    vals = values()
    html = PAGE.read_text()
    bad, used = [], set()

    def sub(m):
        head, src, key, text, tail = m.groups()
        if key not in vals[src]:
            bad.append(f"{src}:{key} is on the page but not in the JSON")
            return m.group(0)
        used.add((src, key))
        want = vals[src][key]
        if text != want:
            bad.append(f"{src}:{key}: page says {text!r}, JSON says {want!r}")
            if write:
                return head + want + tail
        return m.group(0)

    new = SPAN.sub(sub, html)
    n = len(SPAN.findall(html))
    if write and new != html:
        PAGE.write_text(new)
        print("page updated from JSON")
    for b in bad:
        print(("FIXED  " if write else "MISMATCH  ") + b)
    unused = [f"{s}:{k}" for s in "nc" for k in vals[s] if (s, k) not in used]
    print(f"{n} numbers on the page, {len(used)} distinct keys, {len(bad)} mismatches"
          + (f"; JSON keys not shown on the page: {', '.join(unused)}" if unused else ""))
    if bad and not write:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
