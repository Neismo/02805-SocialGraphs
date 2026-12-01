# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2"]
# ///
"""Week 5 go-nuts: check the word list against the reading, and check our own code.

Run after link_lines.py (and after hand_labels.tsv is filled in):
    uv run scripts/week5/validate.py [path/to/marvel_pages.zip]

Checks (each prints, and all numbers go to docs/week5/checks.json for the page):
  A. the hand-read lines are still exactly the lines the pipeline produces
  B. word list vs reading: per class, how many calls held up (precision) and how
     many real relationships it caught (recall), census and random sample apart
  C. a second, independent implementation of the word-list labelling (plain
     regex + str.replace, no sklearn) must give the same labels on all lines
  D. link counts re-derived from the raw TSV with the csv module (no networkx),
     and every "no line found" edge confirmed by a plain substring search
  E. the "Spider-Man is a magazine" count: our reading's title notes against a
     mechanical rule written for it (issue numbers, subtitles, series names)
  F. a second reader (second_reading.tsv, made blind to our verdicts):
     agreement with us, and the census counts under their reading
  G. how often the name match hit the wrong character (reading notes that start
     'wrong referent'), census and random sample apart
"""

import csv
import json
import math
import re
import sys
import urllib.parse
import zipfile
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
ZIP = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "marvel_pages.zip"
HERE = ROOT / "scripts" / "week5"
CLASSES = ["FEUD", "ALLY", "FAMILY", "ROMANCE"]

lines = pd.read_csv(HERE / "out" / "lines.tsv", sep="\t", keep_default_na=False)
hand = pd.read_csv(HERE / "hand_labels.tsv", sep="\t", keep_default_na=False)
payload = json.loads((ROOT / "docs" / "week5" / "lines.json").read_text())
checks: dict = {}


def as_set(s: str) -> set[str]:
    return {x for x in s.split(",") if x and x != "NONE"}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for k successes out of n (good at small n)."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (centre - half, centre + half)


# --- A. the reading is about the lines we actually ship ---------------------
merged = hand.merge(lines, on=["source", "target"], suffixes=("_hand", ""))
assert len(merged) == len(hand), "every hand-read edge must still exist"
changed = merged[merged.line_hand != merged.line]
assert changed.empty, f"{len(changed)} hand-read lines changed since reading:\n{changed}"
merged["pred"] = merged.labels.map(as_set)
merged["truth"] = merged.verdict.map(as_set)
print(f"A. {len(merged)} hand-read lines match the pipeline's current output")


# --- B. word list vs reading -------------------------------------------------
def compare(df: pd.DataFrame, truth_col: str = "truth") -> dict:
    out = {"n": len(df), "exact": int(sum(p == t for p, t in zip(df.pred, df[truth_col])))}
    for c in CLASSES + ["NONE"]:
        if c == "NONE":
            p = df.pred.map(lambda s: not s)
            t = df[truth_col].map(lambda s: not s)
        else:
            p = df.pred.map(lambda s, c=c: c in s)
            t = df[truth_col].map(lambda s, c=c: c in s)
        both, said, real = int((p & t).sum()), int(p.sum()), int(t.sum())
        out[c] = {
            "said": said, "real": real, "both": both,
            "false_alarm": said - both, "missed": real - both,
            "precision": both / said if said else None,
            "precision_ci": wilson(both, said),
            "recall": both / real if real else None,
        }
    return out


for name in ["census", "random"]:
    res = compare(merged[merged.set == name])
    checks[name] = res
    print(f"B. {name}: n={res['n']}, word list exactly right on {res['exact']}")
    for c in CLASSES + ["NONE"]:
        r = res[c]
        prec = "  -" if r["precision"] is None else f"{r['precision']:.0%}"
        print(f"     {c:8s} said {r['said']:3d}  real {r['real']:3d}  both {r['both']:3d}"
              f"  precision {prec}")

census = merged[merged.set == "census"]
# What were the word list's false feuds about Spider-Man, according to the reading?
false_feud = census[census.pred.map(lambda s: "FEUD" in s) & ~census.truth.map(lambda s: "FEUD" in s)]
checks["census_false_feud"] = {
    "n": len(false_feud),
    "read_as_ally": int(false_feud.truth.map(lambda s: "ALLY" in s).sum()),
    "read_as_none": int(false_feud.truth.map(lambda s: not s).sum()),
}
print(f"B. census false FEUD calls: {checks['census_false_feud']}")
checks["census_title"] = int(census.note.str.startswith("title").sum())
checks["random_title"] = int(merged[merged.set == "random"].note.str.startswith("title").sum())
checks["census_title_ci"] = wilson(checks["census_title"], len(census))
checks["random_title_ci"] = wilson(checks["random_title"], int((merged.set == "random").sum()))

# --- C. second implementation of the word list -------------------------------
nodes = pd.read_csv(ROOT / "docs/data/week1_nodes.tsv", sep="\t", comment="#", quoting=3)
titles = [n.replace("_", " ") for n in nodes.node_id]
names = set()
for t in titles:
    m = re.match(r"^(.*?) \((.*)\)$", t)
    names.update([m.group(1), m.group(2)] if m else [t])
cue_class = {w: c for c, ws in payload["cues"].items() for w in ws}
cue_re = re.compile(r"(?<![a-z])(" + "|".join(sorted(cue_class, key=len, reverse=True))
                    + r")(?![a-z])")


def labels_again(sentence: str) -> set[str]:
    s = sentence
    for nm in sorted(names, key=len, reverse=True):   # blank names, longest first
        s = s.replace(nm, " ")
    s = s.lower().replace("é", "e")
    return {cue_class[w] for w in cue_re.findall(s)}


found = lines[lines.found.astype(str) == "True"]
again = found.line.map(labels_again)
first = found.labels.map(as_set)
disagree = found[[a != b for a, b in zip(again, first)]]
checks["recount"] = {"lines": len(found), "disagree": len(disagree)}
print(f"C. independent recount of word-list labels: {len(found) - len(disagree)}"
      f" of {len(found)} lines agree")
for r in disagree.head(5).itertuples():
    print(f"     {r.source} -> {r.target}: pipeline {r.labels!r} vs recount "
          f"{sorted(labels_again(r.line))}")

# --- D. link counts from the raw TSV, and the edges with no line -------------
with open(ROOT / "docs/data/week1_edges.tsv") as f:
    raw = [row for row in csv.reader(f, delimiter="\t") if row and not row[0].startswith("#")]
into_spidey = [s for s, t in raw if t == "Spider-Man"]
with zipfile.ZipFile(ZIP) as z:
    text = {urllib.parse.unquote(n.split("/")[-1][:-4]): z.read(n).decode("utf-8")
            for n in z.namelist() if n.endswith(".txt") and "README" not in n}
# a page "contains" Spider-Man if the plain substring is there at all
spidey_on_page = sum("Spider-Man" in text[s] for s in into_spidey)
checks["links"] = {"edges": len(raw), "into_spiderman": len(into_spidey),
                   "into_spiderman_with_line": int((census.set == "census").sum()),
                   "into_spiderman_substring": spidey_on_page}
print(f"D. raw TSV: {len(raw)} edges, {len(into_spidey)} into Spider-Man;"
      f" Spider-Man substring on {spidey_on_page} of those pages;"
      f" pipeline found a line on {len(census)}")

missing = lines[lines.found.astype(str) != "True"]


def base(node_id: str) -> str:
    """'Venom_(character)' -> 'Venom': the title without any parenthetical."""
    return re.sub(r" \(.*\)$", "", node_id.replace("_", " "))


why = Counter()
for r in missing.itertuples():
    b = base(r.target)
    if b not in text[r.source]:
        why["absent"] += 1            # the link's anchor text was some other name
    elif b == base(r.source):
        why["own_name"] += 1          # e.g. Spider-Man (Mangaverse) -> Spider-Man
    else:
        why["other"] += 1             # glued ("Deathloks") or inside a longer name
checks["no_line"] = {"edges": len(missing), **why}
print(f"D. {len(missing)} edges without a line: target's base name absent from the"
      f" page on {why['absent']}, same as the page's own name on {why['own_name']},"
      f" present only glued/inside a longer name on {why['other']}")

# --- E. "Spider-Man the magazine": a mechanical rule vs our reading ----------
# Kept deliberately generic (comic-citation markers only), so it is a second
# opinion rather than a copy of our notes: a "Spider-Man" mention is part of a
# title if it is followed by an issue/volume marker (#, vol., Annual), a colon
# (subtitle) or a slash (crossover title), or preceded by one of the series
# words Amazing / Spectacular / Ultimate / Web of / "Peter Parker:".
TITLE_AFTER = re.compile(r"^(?:\s*(?:\(vol\.|vol\.|Vol\.|Annual|#)|:|/)")
TITLE_BEFORE = re.compile(r"(?:Amazing|Spectacular|Ultimate|Web of|Peter Parker:)\s*$")


def only_titles(sentence: str) -> bool:
    hits = list(re.finditer(r"(?<![\w-])Spider-Man(?![\w-])", sentence))
    return bool(hits) and all(
        TITLE_AFTER.search(sentence[h.end():h.end() + 20])
        or TITLE_BEFORE.search(sentence[max(0, h.start() - 30):h.start()])
        for h in hits)


rule = census.line.map(only_titles)
noted = census.note.str.startswith("title")
checks["title_rule"] = {"rule": int(rule.sum()), "reading": int(noted.sum()),
                        "both": int((rule & noted).sum()),
                        "rule_only": census[rule & ~noted].source.tolist(),
                        "reading_only": census[~rule & noted].source.tolist()}
print(f"E. title rule flags {int(rule.sum())}, reading notes {int(noted.sum())},"
      f" both {int((rule & noted).sum())}")
print(f"     rule only: {checks['title_rule']['rule_only']}")
print(f"     reading only: {checks['title_rule']['reading_only']}")

# --- F. the second reader ----------------------------------------------------
r2_path = HERE / "second_reading.tsv"
if r2_path.exists():
    r2 = pd.read_csv(r2_path, sep="\t", keep_default_na=False)
    m2 = merged.merge(r2, on="id")
    assert len(m2) == len(merged)
    m2["truth2"] = m2.verdict2.map(as_set)
    same = int(sum(a == b for a, b in zip(m2.truth, m2.truth2)))
    per_class = {}
    for c in CLASSES:
        a = m2.truth.map(lambda s, c=c: c in s)
        b = m2.truth2.map(lambda s, c=c: c in s)
        po = float((a == b).mean())
        pe = float(a.mean() * b.mean() + (1 - a.mean()) * (1 - b.mean()))
        per_class[c] = {"agree": po, "kappa": (po - pe) / (1 - pe), "us": int(a.sum()),
                        "them": int(b.sum())}
    c2 = m2[m2.set == "census"]
    checks["reader2"] = {
        "n": len(m2), "same": same, "per_class": per_class,
        "census": {c: int(c2.truth2.map(lambda s, c=c: c in s).sum()) for c in CLASSES}
        | {"NONE": int(c2.truth2.map(lambda s: not s).sum())},
        "census_vs_wordlist": compare(c2.assign(), truth_col="truth2"),
        # disagreements where we read a feud or an alliance and reader 2 read no relationship
        "we_rel_they_none": int(sum(bool(a) and a <= {"FEUD", "ALLY"} and not b
                                    for a, b in zip(m2.truth, m2.truth2))),
    }
    print(f"F. second reader: same verdict as ours on {same} of {len(m2)} lines")
    for c, v in per_class.items():
        print(f"     {c:8s} agree {v['agree']:.0%}  kappa {v['kappa']:.2f}"
              f"  (us {v['us']}, them {v['them']})")
    print(f"     census under reader 2: {checks['reader2']['census']}")
else:
    print("F. no second_reading.tsv yet - skipped")

# --- G. the concordance's own error: lines whose name hit is another character --
# e.g. Spider-Man Noir's page calling itself "Spider-Man", or "Power Man" meaning
# Luke Cage. The reading marks these NONE with a note starting "wrong referent".
wrong = merged[merged.note.str.startswith("wrong referent")]
checks["wrong_referent"] = {
    "census": int((wrong.set == "census").sum()),
    "random": int((wrong.set == "random").sum()),
    "edges": [f"{r.source}->{r.target}" for r in wrong.itertuples()],
}
print(f"G. wrong-character name hits: {checks['wrong_referent']}")

# --- the Bugle quote, verbatim from the Spider-Man page ----------------------
m = re.search(r'In the first issue of The Amazing Spider-Man, J\. Jonah Jameson[^"]*"Spider-Man menace"\.',
              text["Spider-Man"])
assert m, "quote not found verbatim"
checks["quote"] = m.group(0)

# Spider-Man's page names his enemies in its overview ("... and enemies Doctor Octopus,
# the Green Goblin, and Venom."); are they even in the network? Compare against page
# titles with any "(...)" disambiguator removed, so "Venom (character)" counts as Venom.
m = re.search(r"\band enemies ([^.]+)\.", text["Spider-Man"])
assert m, "enemies sentence not found"
enemies = [re.sub(r"^(and )?the ", "", e.strip()) for e in re.split(r",\s*(?:and\s+)?", m.group(1))]
base_titles = {re.sub(r"\s*\(.*\)$", "", t) for t in titles}
checks["villains_in_network"] = {v: v in base_titles for v in enemies}
print(f"   Spider-Man's listed enemies in the network: {checks['villains_in_network']}")

# --- whole-network word-list totals (no reading behind these!) ---------------
net = Counter()
for s in first:
    for c in s:
        net[c] += 1
    net["NONE"] += not s
checks["network"] = {"lines": len(found), **net}
checks["in_degree_rank"] = sorted(payload["in_degree"].items(), key=lambda kv: -kv[1])[:5]

# --- the read lines, for the page's wire (verdicts + notes; text is in lines.json)
r2 = (pd.read_csv(r2_path, sep="\t", keep_default_na=False).set_index("id")
      if r2_path.exists() else None)
reading = [{"id": int(r.id), "set": r.set, "s": r.source, "t": r.target,
            "read": sorted(r.truth), "note": r.note,
            "read2": (sorted(as_set(r2.loc[r.id, "verdict2"])) if r2 is not None else None)}
           for r in merged.itertuples()]
(ROOT / "docs" / "week5" / "reading.json").write_text(
    json.dumps(reading, ensure_ascii=False, separators=(",", ":")))

out = ROOT / "docs" / "week5" / "checks.json"
out.write_text(json.dumps(checks, indent=1, default=lambda o: list(o)))
print(f"wrote {out.relative_to(ROOT)}")
