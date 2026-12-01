# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "vaderSentiment==3.3.2",
#     "transformers==5.24.1",
#     "torch==2.15.0",
# ]
# ///
"""Take the four instruments into the wild: every sentence of the 303 Marvel pages.

    uv run scripts/week7/run_corpus.py --zip path/to/marvel_pages.zip

Writes docs/week7/data/wild.json:
  * label shares per instrument, in plot-summary sections vs. reception sections
  * how often the instruments agree with each other
  * the name-swap attack replayed on real sentences (character name / "Marvel" -> "Alex")
  * the sentences where the instruments disagree most, with every score
  * a fixed random sample of sentences for the grep box on the page
Scores are cached in ~/.cache/02805-week7 (the transformer pass takes ~15 min on a laptop CPU).
"""

import argparse
import gzip
import hashlib
import json
import random
import re
from collections import Counter
from pathlib import Path

from corpus import DEFAULT_ZIP, REPO, corpus_sentences, load_node_names
from instruments import CACHE, DISTILBERT, INSTRUMENTS, ROBERTA

OUT = REPO / "docs" / "week7" / "data" / "wild.json"
KEYS = list(INSTRUMENTS)  # labmt, vader, distilbert, roberta

SEED = 7                 # fixes the random sample shown in the grep box
SAMPLE_SIZE = 1500       # sentences shipped to the page for browsing (~300 kB)
TOP_DISAGREE = 12        # rows in the disagreement table, at most one per page
# Placeholders for the name-swap replay. Both are in neither word list as scored words
# ("alex" and "sam" sit inside LabMT's 4-6 stop band; VADER has no entry), so for the
# lexicons the swap removes the name's sentiment and nothing else. The second one is only
# there to show the transformer flips are not about the particular placeholder.
PLACEHOLDER, PLACEHOLDER_2 = "Alex", "Sam"
# Plot-event words for the "violence in the wild" count: a fixed, short, readable list.
VIOLENCE = re.compile(r"\b(kill|kills|killed|killing|murder|murders|murdered|destroy|destroys|"
                      r"destroyed|death|dies|died|dead|defeat|defeats|defeated|attack|attacks|"
                      r"attacked|battle|battles|fight|fights|fought|villain|villains|war)\b", re.I)


def cache_path(texts: list[str], tag: str, key: str) -> Path:
    """One cache file per instrument, named by a hash of the exact input and model versions."""
    h = hashlib.sha256(("\n".join(texts) + repr(DISTILBERT) + repr(ROBERTA)).encode()).hexdigest()[:16]
    return CACHE / f"scores_{tag}_{key}_{h}.json.gz"


def score_all(texts: list[str], tag: str) -> dict[str, list]:
    """{instrument: [[score, label], ...]}, cached on disk so a re-run is instant."""
    out = {}
    for key, instrument in INSTRUMENTS.items():
        path = cache_path(texts, tag, key)
        if path.exists():
            out[key] = json.loads(gzip.decompress(path.read_bytes()))
            continue
        print(f"  scoring {len(texts)} sentences with {key} ...", flush=True)
        out[key] = [[round(r["score"], 4), r["label"]] for r in instrument(texts)]
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress(json.dumps(out[key]).encode()))
    return out


def character_name(display: str) -> str:
    """'Abomination (character)' -> 'Abomination': drop Wikipedia's disambiguation."""
    return re.sub(r"\s*\(.*\)$", "", display)


def swap_names(text: str, name: str, placeholder: str) -> str:
    text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", placeholder, text)
    return re.sub(r"\bMarvel\b", placeholder, text)


def shares(labels: list[str]) -> dict:
    """Share of each label, plus the raw counts so the page can quote exact numbers."""
    c = Counter(labels)
    n = len(labels)
    return ({k: round(c[k] / n, 4) for k in ("pos", "neu", "neg")}
            | {"n": n, "count": {k: c[k] for k in ("pos", "neu", "neg")}})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", type=Path, default=DEFAULT_ZIP)
    args = ap.parse_args()

    rows = corpus_sentences(args.zip)
    texts = [r["text"] for r in rows]
    print(f"{len(rows)} sentences from {len({r['page'] for r in rows})} pages")
    scores = score_all(texts, "corpus")
    for i, r in enumerate(rows):
        for k in KEYS:
            r[k] = scores[k][i]   # [score, label]

    # ---- 1. plot summary vs reception: does the instrument measure opinion or events?
    by_section = {}
    for sec in ("plot", "reception", "lead", "publication", "powers", "media"):
        sub = [r for r in rows if r["section"] == sec]
        by_section[sec] = {k: shares([r[k][1] for r in sub]) for k in KEYS}
    plot = [r for r in rows if r["section"] == "plot"]
    plot_violent = [r for r in plot if VIOLENCE.search(r["text"])]
    plot_calm = [r for r in plot if not VIOLENCE.search(r["text"])]
    violence = {
        "words": VIOLENCE.pattern[3:-3].split("|"),
        "share_of_plot_with_violence_word": round(len(plot_violent) / len(plot), 4),
        "with": {k: shares([r[k][1] for r in plot_violent]) for k in KEYS},
        "without": {k: shares([r[k][1] for r in plot_calm]) for k in KEYS},
    }

    # ---- 2. agreement between instruments (same label, and same sign when both take a side)
    agreement = {}
    for a in KEYS:
        for b in KEYS:
            if a >= b:
                continue
            same = sum(r[a][1] == r[b][1] for r in rows)
            sided = [r for r in rows if r[a][1] != "neu" and r[b][1] != "neu"]
            agreement[f"{a}|{b}"] = {
                "same_label": round(same / len(rows), 4),
                "same_sign_when_both_sided": round(sum(r[a][1] == r[b][1] for r in sided) / len(sided), 4),
                "n_both_sided": len(sided),
            }
    all_four_same = sum(len({r[k][1] for k in KEYS}) == 1 for r in rows)
    split = [r for r in rows if {"pos", "neg"} <= {r[k][1] for k in KEYS}]

    # ---- 3. the NAME attack replayed on real sentences
    names = {pid: character_name(n) for pid, n in load_node_names().items()}
    swapped = []
    for i, r in enumerate(rows):
        t1 = swap_names(r["text"], names[r["page"]], PLACEHOLDER)
        if t1 != r["text"]:
            swapped.append((i, t1, swap_names(r["text"], names[r["page"]], PLACEHOLDER_2)))
    s1 = score_all([t for _, t, _ in swapped], "swap_alex")
    s2 = score_all([t for _, _, t in swapped], "swap_sam")
    name_swap = {"n_sentences_with_name": len(swapped), "flips": {}, "flips_sam": {}, "examples": {}}
    for k in KEYS:
        flipped = [(j, i) for j, (i, _, _) in enumerate(swapped) if s1[k][j][1] != rows[i][k][1]]
        name_swap["flips"][k] = len(flipped)
        name_swap["flips_sam"][k] = sum(s2[k][j][1] != rows[i][k][1] for j, (i, _, _) in enumerate(swapped))
        # the 4 flips with the biggest score jump, to show on the page
        flipped.sort(key=lambda ji: -abs(s1[k][ji[0]][0] - rows[ji[1]][k][0]))
        name_swap["examples"][k] = [{
            "page": rows[i]["page"], "text": rows[i]["text"], "swapped": swapped[j][1],
            "before": rows[i][k], "after": s1[k][j],
        } for j, i in flipped[:4]]
    # how many sentences contain the publisher's name at all, and how VADER treats them
    with_marvel = [r for r in rows if re.search(r"\bMarvel\b", r["text"])]
    name_swap["n_with_word_marvel"] = len(with_marvel)

    # ---- 4. biggest disagreements: some instrument says pos, another says neg;
    # rank by the spread of the four scores, keep one sentence per page.
    split.sort(key=lambda r: (-(max(r[k][0] for k in KEYS) - min(r[k][0] for k in KEYS)), r["page"], r["text"]))
    top, seen = [], set()
    for r in split:
        if r["page"] in seen:
            continue
        seen.add(r["page"])
        top.append(r)
        if len(top) == TOP_DISAGREE:
            break

    # ---- 5. a fixed random sample for the grep box
    rng = random.Random(SEED)
    sample = rng.sample(rows, SAMPLE_SIZE)
    shown = {id(r) for r in sample}
    sample += [r for r in top if id(r) not in shown]

    pages = sorted({r["page"] for r in rows})
    page_ix = {p: i for i, p in enumerate(pages)}
    sections = sorted({r["section"] for r in rows})
    sec_ix = {s: i for i, s in enumerate(sections)}

    CODE = {"pos": "+", "neg": "-", "neu": "0"}   # one character per instrument, in KEYS order

    def compact(r):
        return [page_ix[r["page"]], sec_ix[r["section"]], r["text"]] + \
               [round(r[k][0], 2) for k in KEYS] + ["".join(CODE[r[k][1]] for k in KEYS)]

    OUT.write_text(json.dumps({
        "n_sentences": len(rows),
        "n_pages": len(pages),
        "section_counts": dict(Counter(r["section"] for r in rows)),
        "overall": {k: shares([r[k][1] for r in rows]) for k in KEYS},
        "by_section": by_section,
        "violence": violence,
        "agreement": agreement,
        "all_four_same_label": round(all_four_same / len(rows), 4),
        "n_split_pos_vs_neg": len(split),
        "name_swap": name_swap,
        "top_disagreements": [{
            "page": r["page"], "section": r["section"], "text": r["text"],
            "scores": {k: r[k] for k in KEYS},
            "violence": bool(VIOLENCE.search(r["text"])),
        } for r in top],
        "pages": pages,
        "sections": sections,
        "sample_columns": ["page", "section", "text"] + KEYS + ["labels"],
        "sample": [compact(r) for r in sample],
    }, ensure_ascii=False, separators=(",", ":")))

    # console summary
    print(f"\nall four give the same label: {all_four_same / len(rows):.1%};  pos-vs-neg splits: {len(split)}")
    for sec in ("plot", "reception"):
        print(sec, {k: (by_section[sec][k]["pos"], by_section[sec][k]["neu"], by_section[sec][k]["neg"]) for k in KEYS})
    print("violence share of plot", violence["share_of_plot_with_violence_word"])
    for side in ("with", "without"):
        print(" ", side, {k: violence[side][k]["neg"] for k in KEYS})
    print("name swap:", name_swap["n_sentences_with_name"], "sentences;", "flips", name_swap["flips"],
          "flips with Sam", name_swap["flips_sam"])
    print("agreement", json.dumps(agreement, indent=0))
    for r in top:
        print(f"  {r['page'][:22]:22} " + " ".join(f"{k[:4]}={r[k][1]}{r[k][0]:+.2f}" for k in KEYS) + "  " + r["text"][:110])


if __name__ == "__main__":
    main()
