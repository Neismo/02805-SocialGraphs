# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Fill the page template with numbers from the analysis, so no number is typed by hand.

    uv run scripts/week5/build_page.py

Reads  scripts/week5/page.template.html, docs/week5/checks.json, docs/week5/lines.json
Writes docs/week5/index.html

Template syntax: {{ path.to.value }} or {{ filter path.to.value }} where the path
walks checks.json (numbers index into lists: in_degree_rank.0.1). Filters:
    n    integer with thousands separator        1551 -> 1,551
    pct  share as a whole percent                0.409 -> 41%
    ci   95% interval as percents                [0.23, 0.61] -> 23–61%
    f2   two decimals                            0.857 -> 0.86
    cues the word list of one class              {{ cues FEUD }}
Every <q data-edge="Source->Target">…</q> on the page is checked to be a verbatim
piece of that edge's line, so a quoted sentence cannot drift from the data.
The build fails on any unknown placeholder.
"""

import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
template = (ROOT / "scripts/week5/page.template.html").read_text()
checks = json.loads((ROOT / "docs/week5/checks.json").read_text())
lines = json.loads((ROOT / "docs/week5/lines.json").read_text())

# a few values that are sums/differences of others (named so the template reads well)
checks["stats"] = lines["stats"]
checks["derived"] = {
    "recount_agree": checks["recount"]["lines"] - checks["recount"]["disagree"],
    "n_cues": sum(len(v) for v in lines["cues"].values()),
    "reader2_disagree": checks["reader2"]["n"] - checks["reader2"]["same"],
    "census_with_rel": checks["census"]["n"] - checks["census"]["NONE"]["real"],
    "n_read": checks["census"]["n"] + checks["random"]["n"],
    "name_mismatch": len(lines["stats"]["name_mismatch"]),
    "spidey_no_line": checks["links"]["into_spiderman"] - checks["census"]["n"],
    "census_title_share": checks["census_title"] / checks["census"]["n"],
}


def lookup(path: str):
    v = checks
    for part in path.split("."):
        v = v[int(part)] if isinstance(v, list) else v[part]
    return v


def fill(m: re.Match) -> str:
    parts = m.group(1).split()
    if parts[0] == "cues":
        return html.escape(", ".join(lines["cues"][parts[1]]))
    filt, path = (parts[0], parts[1]) if len(parts) == 2 else ("raw", parts[0])
    v = lookup(path)
    if filt == "n":
        return f"{v:,}"
    if filt == "pct":
        return f"{round(100 * v)}%"
    if filt == "ci":
        return f"{round(100 * v[0])}–{round(100 * v[1])}%"
    if filt == "f2":
        return f"{v:.2f}"
    if filt == "raw":
        return html.escape(str(v))
    raise ValueError(f"unknown filter {filt!r}")


# prose that is not a number but still rests on the data: the limitation paragraph says
# only Venom, of the three enemies Spider-Man's page lists, is a node in the network
# the kappa sentence names FEUD as the lowest and ROMANCE as the highest class
kappa = {c: v["kappa"] for c, v in checks["reader2"]["per_class"].items()}
assert min(kappa, key=kappa.get) == "FEUD" and max(kappa, key=kappa.get) == "ROMANCE", kappa
assert checks["villains_in_network"] == {"Doctor Octopus": False, "Green Goblin": False, "Venom": True}

page = re.sub(r"\{\{\s*([^}]+?)\s*\}\}", fill, template)
assert "{{" not in page and "}}" not in page, "unfilled placeholder"

# quoted lines must be verbatim pieces of the edge's line
edge_line = {f"{e['s']}->{e['t']}": e["line"] for e in lines["edges"] if e["line"]}
quotes = re.findall(r'<q data-edge="([^"]+)">(.*?)</q>', page, flags=re.S)
for edge, text in quotes:
    plain = html.unescape(re.sub(r"<[^>]+>", "", text)).strip()
    assert plain in edge_line[edge], f"quote not in line of {edge}: {plain!r}"

out = ROOT / "docs/week5/index.html"
out.write_text(page)
print(f"wrote {out.relative_to(ROOT)}; {len(quotes)} quotes checked against the data")
