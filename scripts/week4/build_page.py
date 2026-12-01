# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Fill the week-4 page template with the numbers analyze.py computed.

    uv run scripts/week4/analyze.py      # -> docs/week4/week4.json
    uv run scripts/week4/build_page.py   # -> docs/week4/index.html

Every number in the page text is a {{placeholder}} filled from week4.json, so no number
on the page is typed by hand. The build fails if a placeholder is left unfilled.
"""

import html
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEMPLATE = REPO / "scripts" / "week4" / "page.html"
DATA = REPO / "docs" / "week4" / "week4.json"
OUT = REPO / "docs" / "week4" / "index.html"

e = html.escape


def links_text(links, k=3):
    """'German philosophy 23 · Early modern & Enlightenment 14 · ...' (largest first)."""
    top = sorted(links.items(), key=lambda kv: -kv[1])[:k]
    return " · ".join(f"{e(name)} {n}" for name, n in top)


def checks_html(checks):
    rows = []
    for c in checks:
        stamp = '<span class="stamp ok">✓ agrees</span>' if c["ok"] else '<span class="stamp diff">≠ differs</span>'
        rows.append(
            f'<li class="{"ok" if c["ok"] else "diff"}">{stamp}'
            f'<div><strong>{e(c["what"])}</strong><br>'
            f'Ours: {e(c["ours"])} &nbsp;·&nbsp; Reference: {e(c["reference"])}'
            f'<br><span class="how">{e(c["how"])}</span></div></li>')
    return "\n".join(rows)


def aristotle_html(runs):
    rows = []
    for r in runs:
        rows.append(f'<li><span class="seed">seed {r["seed"]}</span> '
                    f'{r["size"]} colleagues incl. {e(", ".join(r["with"]))}</li>')
    return "\n".join(rows)


def main():
    d = json.loads(DATA.read_text())
    a = d["awards"]
    values = {f"fmt.{k}": e(v) for k, v in d["fmt"].items()}
    values.update({f"settings.{k}": e(v) for k, v in d["settings"].items()})

    def person(prefix, c):
        """name, links, security etc. of one award winner, as {{prefix.field}}"""
        values.update({
            f"{prefix}.name": e(c["name"]), f"{prefix}.deg": str(c["deg"]),
            f"{prefix}.security": str(c["security"]), f"{prefix}.stayL": str(c["stayL"]),
            f"{prefix}.stayI": str(c["stayI"]), f"{prefix}.dept": e(c["dept"]),
            f"{prefix}.team": e(c["team"]), f"{prefix}.links": links_text(c["links"]),
        })

    person("con", a["contested"][0])
    person("hot1", a["hot_desk"][0])
    person("hot2", a["hot_desk"][1])
    person("steady", a["steady"][0])
    person("ari", a["aristotle"])
    values.update({
        "CHECKS": checks_html(d["checks"]),
        "N_CHECKS": str(len(d["checks"])),
        "N_CHECKS_OK": str(sum(c["ok"] for c in d["checks"])),
        "ARISTOTLE_RUNS": aristotle_html(a["aristotle_runs"]),
        "steady.others": e(", ".join(c["name"] for c in a["steady"][1:])),
        "pol.louvain": e(" · ".join(f"{k} {v}" for k, v in d["polish"]["louvain"].items())),
        "pol.infomap": e(" · ".join(f"{k} {v}" for k, v in d["polish"]["infomap"].items())),
    })
    # the biggest Infomap team, and the Louvain department it borrows most from
    dept_size = {x["id"]: x["size"] for x in d["depts"]}
    big = max(d["teams"], key=lambda t: t["size"])
    borrowed = [(int(k), v) for k, v in big["split"].items() if int(k) != big["home"]]
    k2, n2 = max(borrowed, key=lambda kv: kv[1])
    values.update({"big.name": e(big["name"]), "big.size": str(big["size"]),
                   "big.n2": str(n2), "big.dept2_size": str(dept_size[k2])})
    # the two-person department and the Paduan team, looked up by their names
    jules = next(x for x in d["depts"] if x["short"] == "The Juleses")
    jules_people = [p for p in d["people"] if p["dept"] == jules["id"]]
    team_by_id = {t["id"]: t for t in d["teams"]}
    values["jules.names"] = e(" and ".join(p["name"] for p in jules_people))
    values["jules.team"] = e(team_by_id[jules_people[0]["team"]]["name"])
    values["jules.links"] = " and ".join(str(p["deg"]) for p in jules_people)
    values["jules.security"] = " and ".join(str(p["stayL"] + p["stayI"]) for p in jules_people)
    padua = next(t for t in d["teams"] if t["name"].startswith("Averroes"))
    dept_name = {x["id"]: x["name"] for x in d["depts"]}
    values["big.dept2"] = e(dept_name[k2])
    values["padua.size"] = str(padua["size"])
    values["padua.k"] = str(len(padua["split"]))
    values["padua.split"] = e(" · ".join(f"{dept_name[int(k)]} {v}" for k, v in padua["split"].items()))

    # the best-connected philosophers moved in more than half the runs (named in the short version)
    n_runs = d["security"]["n_runs"]
    movers = [p for p in d["people"] if p["stayL"] + p["stayI"] <= n_runs // 2]
    movers.sort(key=lambda p: -p["deg"])
    values["movers.top"] = e(", ".join(p["name"] for p in movers[:5]))
    # Avicenna-Galileo and null-model numbers, ours and the course's, taken from the check list
    chk = {c["what"].split(":")[0]: c for c in d["checks"]}
    ag = chk["Avicenna and Galileo Galilei share a department"]
    values["ag.ours"] = e(ag["ours"].split(" of ")[0])
    values["ag.ref"] = e(ag["reference"].split(" (")[0])
    values["null.ref"] = e(chk["Degree-preserving null"]["reference"].split(" (")[0])

    page = TEMPLATE.read_text()

    def fill(m):
        key = m.group(1)
        if key not in values:
            raise KeyError(f"no value for placeholder {{{{{key}}}}}")
        return values[key]

    page = re.sub(r"\{\{\s*([\w.]+)\s*\}\}", fill, page)
    assert "{{" not in page, "unfilled placeholder"
    OUT.write_text(page)
    print(f"wrote {OUT.relative_to(REPO)}")


if __name__ == "__main__":
    main()
