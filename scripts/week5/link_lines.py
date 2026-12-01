# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "networkx>=3.3", "scikit-learn>=1.5"]
# ///
"""Week 5 go-nuts: turn every Marvel link into a sentence, and label it.

For every directed link A -> B in the week-1 network we pull ONE line of text:
the first sentence on A's Wikipedia page that names B (a concordance with one
line per edge). Then a small word list labels the line FEUD / ALLY / FAMILY /
ROMANCE, or nothing. The labelling is a Bag-of-Words product: a line x cue-word
count matrix (sklearn CountVectorizer with a fixed vocabulary) times a
cue-word x class indicator matrix.

Run from the repo root:
    uv run scripts/week5/link_lines.py [path/to/marvel_pages.zip]
The zip is the course's week-5 text release; it is NOT committed. Default path
is data/marvel_pages.zip (the repo's git-ignored local data folder).

Writes
    docs/week5/lines.json        every edge with its line + labels (the page reads this)
    scripts/week5/out/lines.tsv  the same, flat, for reading in a spreadsheet
"""

import json
import re
import sys
import urllib.parse
import zipfile
from pathlib import Path

import networkx as nx
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import CountVectorizer

ROOT = Path(__file__).resolve().parents[2]
ZIP = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "marvel_pages.zip"
OUT_JSON = ROOT / "docs" / "week5" / "lines.json"
OUT_TSV = ROOT / "scripts" / "week5" / "out" / "lines.tsv"

# ---------------------------------------------------------------------------
# 1. Load network (nodes FIRST, so the 17 isolates survive) and the 303 pages
# ---------------------------------------------------------------------------
nodes = pd.read_csv(ROOT / "docs/data/week1_nodes.tsv", sep="\t", comment="#", quoting=3)
edges = pd.read_csv(ROOT / "docs/data/week1_edges.tsv", sep="\t", comment="#",
                    names=["source", "target"])
G = nx.DiGraph()
G.add_nodes_from(nodes.node_id)
G.add_edges_from(edges.itertuples(index=False))
assert (G.number_of_nodes(), G.number_of_edges()) == (303, 1784)

with zipfile.ZipFile(ZIP) as z:
    pages = {
        urllib.parse.unquote(n.split("/")[-1][:-4]): z.read(n).decode("utf-8")
        for n in z.namelist()
        if n.endswith(".txt") and "README" not in n
    }
assert set(pages) == set(nodes.node_id), "page keys must equal node ids"
# Names come from the node_id (= the Wikipedia title the link points to), NOT the
# `name` column: for 5 of 303 nodes that column is a different label than the
# page (Phoenix_Force is "Phoenix (Guardians of the Galaxy)", Anne_Weying is
# "She-Venom (Patricia Robertson)"), which would make us search for the wrong name.
name_of = {n: n.replace("_", " ") for n in nodes.node_id}
mismatch = [n for n, nm in zip(nodes.node_id, nodes.name) if name_of[n] != nm]
print(f"node_id vs name column disagree for {len(mismatch)} nodes: {mismatch}")

# ---------------------------------------------------------------------------
# 2. Names: how might page A refer to character B?
#    Title "Spider-Woman (Jessica Drew)" -> aliases ["Jessica Drew", "Spider-Woman"].
#    A parenthetical that is only a Wikipedia disambiguator ("(character)",
#    "(Marvel Comics)", ...) is dropped, not used as a name.
# ---------------------------------------------------------------------------
DISAMBIGUATORS = {
    "character", "characters", "comics", "Marvel Comics", "Marvel",
    "Ultimate Marvel character", "X-Men film series", "Inhuman",
    "Guardians of the Galaxy", "Morituri", "Heroes for Hire", "New Universe",
    "Marvel Mangaverse", "Marvel)",
}


def aliases(title: str) -> list[str]:
    m = re.match(r"^(.*?) \((.*)\)$", title)
    if not m:
        return [title]
    base, paren = m.group(1), m.group(2)
    return ([paren] if paren not in DISAMBIGUATORS else []) + [base]


alias_of = {n: aliases(name_of[n]) for n in nodes.node_id}
all_aliases = sorted({a for al in alias_of.values() for a in al}, key=len, reverse=True)


def name_regex(alias: str) -> re.Pattern:
    # a name must not be glued to letters/digits/hyphens on either side:
    # "Hulk" does not match inside "She-Hulk"; "Spider-Man's" still matches.
    return re.compile(r"(?<![\w-])" + re.escape(alias) + r"(?![\w-])")


NAME_RE = {a: name_regex(a) for a in all_aliases}
# "longest name wins": a hit for "Spider-Man" inside "Spider-Man Noir" (another
# node's name) does not count as Spider-Man.
LONGER = {a: [b for b in all_aliases if a != b and a in b] for a in all_aliases}

# ---------------------------------------------------------------------------
# 3. Sentences. Paragraphs are lines of the plain-text page; inside a paragraph
#    we split after . ! ? followed by space and a capital/digit/quote, unless the
#    piece ends in a known abbreviation (Dr. / Ms. / vol. / U.S. / single initial).
#    A closing quote or bracket right after the stop stays WITH its sentence
#    (lookbehinds, not part of the separator), so every line is verbatim page text.
# ---------------------------------------------------------------------------
CANDIDATE_BREAK = re.compile(
    r"(?:(?<=[.!?])|(?<=[.!?][\"”’)])|(?<=[.!?][\"”’)][\"”’)]))\s+(?=[\"“(A-Z0-9])"
)
ABBREVIATION_END = re.compile(
    r"\b(?:Dr|Mr|Mrs|Ms|St|Lt|Gen|Capt|Col|Sgt|Prof|Jr|Sr|Inc|Bros|vs|vol|Vol|No|Nos"
    r"|U\.S|U\.K|S\.H\.I\.E\.L\.D|[A-Z])\.$"
)


def sentences(text: str) -> list[str]:
    out = []
    for para in text.split("\n"):
        para = para.strip()
        if not para:
            continue
        current = ""
        for piece in CANDIDATE_BREAK.split(para):
            current = f"{current} {piece}" if current else piece
            if not ABBREVIATION_END.search(current):
                out.append(current.strip())
                current = ""
        if current:
            out.append(current.strip())
    return out


sents = {n: sentences(t) for n, t in pages.items()}


def first_mention(source: str, target: str):
    """First sentence on source's page naming target -> (index, sentence, start, end, alias).

    A name that is also one of the SOURCE's own names is skipped: the Ghost Rider
    (Danny Ketch) page calling itself "Ghost Rider" is not a mention of the
    separate Ghost Rider page.
    """
    own = set(alias_of[source])
    usable = [a for a in alias_of[target] if a not in own]
    for i, s in enumerate(sents[source]):
        best = None
        for a in usable:
            for m in NAME_RE[a].finditer(s):
                inside_longer = any(
                    lm.start() <= m.start() and m.end() <= lm.end()
                    for b in LONGER[a] for lm in NAME_RE[b].finditer(s)
                )
                if not inside_longer and (best is None or m.start() < best[0]):
                    best = (m.start(), m.end(), a)
                    break
        if best:
            return i, s, best[0], best[1], best[2]
    return None


# ---------------------------------------------------------------------------
# 4. The word list. Designed once, before reading any validation lines, from
#    the course's suggestion (enemy, ally, married, teammate, killed) plus the
#    obvious inflections/synonyms. Matching is on lowercase letter-runs, so
#    "arch-enemy" -> arch, enemy and "teammate's" -> teammate, s.
# ---------------------------------------------------------------------------
CUES = {
    "FEUD": """enemy enemies archenemy archenemies nemesis foe foes rival rivals rivalry
               fight fights fought fighting battle battles battled battling attack attacks
               attacked attacking defeat defeats defeated kill kills killed killing
               murder murders murdered betray betrays betrayed betrayal""",
    "ALLY": """ally allies allied alliance teammate teammates team teams teamed partner
               partners partnered friend friends friendship mentor mentors mentored
               sidekick sidekicks alongside join joins joined recruit recruits recruited
               member members help helps helped helping""",
    "FAMILY": """father mother son daughter brother sister sibling siblings twin twins
                 parent parents cousin cousins uncle aunt niece nephew grandfather
                 grandmother grandson granddaughter stepfather stepmother sons daughters
                 brothers sisters child children""",
    "ROMANCE": """love loves loved lover lovers romance romantic romantically girlfriend
                  boyfriend wife husband married marry marries marriage wed wedding
                  dating dated kiss kissed kisses fiance fiancee affair crush spouse""",
}
CLASSES = list(CUES)
cue_words = [w for c in CLASSES for w in CUES[c].split()]
assert len(cue_words) == len(set(cue_words)), "a cue word sits in two classes"
cue_class = {w: c for c in CLASSES for w in CUES[c].split()}


def mask_names(s: str) -> str:
    """Blank every character name before looking for cue words, so that
    'Father Time' or 'Crane Mother' is nobody's parent."""
    for a in all_aliases:  # longest first
        s = NAME_RE[a].sub(" ", s)
    return s


# ---------------------------------------------------------------------------
# 5. One line per edge
# ---------------------------------------------------------------------------
rows = []
for source, target in edges.itertuples(index=False):
    hit = first_mention(source, target)
    row = {"source": source, "target": target, "found": hit is not None}
    if hit:
        idx, s, a, b, alias = hit
        row.update(sent_index=idx, line=s, start=a, end=b, alias=alias,
                   masked=mask_names(s).replace("é", "e"))
    rows.append(row)
df = pd.DataFrame(rows)
found = df[df.found].copy()

# Bag of Words over the cue vocabulary only: X[line, word] = count
vec = CountVectorizer(vocabulary=cue_words, lowercase=True, token_pattern=r"[a-z]+")
X = vec.fit_transform(found.masked)
# M[word, class] = 1 if the word is a cue for that class
M = np.zeros((len(cue_words), len(CLASSES)), dtype=int)
for j, w in enumerate(vec.get_feature_names_out()):
    M[j, CLASSES.index(cue_class[w])] = 1
class_counts = (X @ M)  # line x class
found["labels"] = [[c for c, k in zip(CLASSES, r) if k > 0] for r in np.asarray(class_counts)]
found["cues"] = [
    sorted({w for w, k in zip(vec.get_feature_names_out(), r) if k > 0})
    for r in X.toarray()
]
df = df.merge(found[["source", "target", "labels", "cues"]], on=["source", "target"], how="left")

# ---------------------------------------------------------------------------
# 6. Report + write
# ---------------------------------------------------------------------------
n_found = int(df.found.sum())
print(f"sentences: {sum(map(len, sents.values()))} across {len(sents)} pages")
print(f"edges: {len(df)}, with a line: {n_found}, without: {len(df) - n_found}")
lab = df[df.found]
for c in CLASSES:
    print(f"  {c:8s} {sum(c in l for l in lab.labels):5d}")
print(f"  {'(none)':8s} {sum(len(l) == 0 for l in lab.labels):5d}")
print(f"  multi-label lines: {sum(len(l) > 1 for l in lab.labels)}")

OUT_TSV.parent.mkdir(parents=True, exist_ok=True)
df.assign(labels=df.labels.map(lambda l: ",".join(l) if isinstance(l, list) else ""),
          cues=df.cues.map(lambda l: ",".join(l) if isinstance(l, list) else "")
          ).drop(columns=["masked"]).to_csv(OUT_TSV, sep="\t", index=False)

short = {n: re.sub(r" \((character|characters|comics|Marvel Comics)\)$", "", name_of[n])
         for n in nodes.node_id}
payload = {
    "stats": {"pages": len(pages), "sentences": sum(map(len, sents.values())),
              "edges": len(df), "with_line": n_found, "name_mismatch": mismatch},
    "classes": CLASSES,
    "cues": {c: CUES[c].split() for c in CLASSES},
    "names": short,
    "in_degree": dict(G.in_degree()),
    "edges": [
        {"s": r.source, "t": r.target, "line": r.line, "a": int(r.start), "b": int(r.end),
         "labels": r.labels, "cues": r.cues}
        if r.found else {"s": r.source, "t": r.target, "line": None}
        for r in df.itertuples()
    ],
}
OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
print(f"wrote {OUT_JSON.relative_to(ROOT)} ({OUT_JSON.stat().st_size // 1024} KB)")
