# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy>=2.0", "scipy>=1.13", "scikit-learn>=1.5", "pandas>=2.2"]
# ///
"""Week 6 go-nuts: re-derive the headline numbers a second, independent way.

build_atlas.py works with sparse matrices; everything here is plain Python loops over the
raw text, or a different library function, so a bug in one is unlikely to be repeated in
the other. Nothing is imported from build_atlas.py.

  1. one PPMI cell, recounted pair by pair with a dict
  2. one TF-IDF weight, recounted with a regex on the raw page
  3. Emma Frost's position on born <-> made, recomputed end to end (own fingerprint, own
     PPMI rows, sklearn's cosine_similarity)
  4. the mutant AUC, recomputed as a Mann-Whitney U statistic (scipy) on a label we derive
     again from the text
  5. the X-Y rank correlation, recomputed as Pearson on pandas ranks
  6. every quote on the page, searched for verbatim in the page text
  7. the 22 lead sentences behind the mutant label, printed for reading by eye
  8. the doubtful pole words: how often 'stars', 'birth', 'evolution' carry another sense
  9. Wolverine's page: how often it tells each origin story
 10. every number written into index.html (data-n / data-c spans) against the JSON

usage (from the repo root):
  uv run scripts/week6/check_atlas.py [--pages data/marvel_pages.zip]
writes docs/week6/checks.json
"""
import argparse
import json
import math
import re
import urllib.parse
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import mannwhitneyu
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
from sklearn.metrics.pairwise import cosine_similarity

ROOT = Path(__file__).resolve().parents[2]
ATLAS = ROOT / "docs" / "week6" / "atlas.json"
OUT = ROOT / "docs" / "week6" / "checks.json"
PAGE = ROOT / "docs" / "week6" / "index.html"
WINDOW, MIN_COUNT, K = 5, 5, 50           # must match build_atlas.py (they are re-stated
                                          # here on purpose rather than imported)
TOL = 1e-9                                # numbers must agree to floating-point noise

# Read by eye from the 22 sentences this script prints in step 7 (re-read them yourself
# before you defend the number): the leads whose 'mutant' does not say the character is one.
# Scarlet Witch was added on review: her lead says "Initially depicted as a mutant", and line 3
# of her page says a later retcon made her "never truly a mutant".
HAND_READ_NOT_A_MUTANT = {"G._W._Bridge": "a human S.H.I.E.L.D. liaison on 'mutant affairs'",
                          "Scarlet_Witch": "'initially depicted as a mutant', later retconned"}


def fmt(v, d):
    """How the page writes a number: fixed decimals, a true minus sign."""
    s = f"{v:.{d}f}" if isinstance(v, float) or d > 0 else f"{v:,}"
    return s.replace("-", "−")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", default=str(ROOT / "data" / "marvel_pages.zip"))
    args = ap.parse_args()
    atlas = json.loads(ATLAS.read_text())
    ci = atlas["checks_input"]
    checks = {}

    with zipfile.ZipFile(args.pages) as z:
        pages = {urllib.parse.unquote(n.split("/")[-1][:-4]): z.read(n).decode("utf-8")
                 for n in z.namelist() if n.endswith(".txt") and "README" not in n}
    names = sorted(pages)

    # tokens again, written differently: replace every non-letter by a space and split
    tokens = {n: [w for w in re.sub(r"[^a-z]+", " ", pages[n].lower()).split() if len(w) >= 2]
              for n in names}
    seen, capital = Counter(), Counter()
    for t in pages.values():
        for w in re.findall(r"[A-Za-z]+", t):
            seen[w.lower()] += 1
            capital[w.lower()] += w[0].isupper()
    uses = Counter(w for t in tokens.values() for w in t)
    content = {w for w, c in uses.items() if c >= MIN_COUNT and w not in ENGLISH_STOP_WORDS
               and not capital[w] > seen[w] / 2}

    # ---- 1. PPMI cell, pair by pair ------------------------------------------------
    pair = defaultdict(Counter)            # pair[w][c] = times c is within +-WINDOW of w
    for n in names:
        t = tokens[n]
        for i, w in enumerate(t):
            if w not in content:
                continue
            for j in range(max(0, i - WINDOW), min(len(t), i + WINDOW + 1)):
                if j != i and t[j] in content:
                    pair[w][t[j]] += 1
    row_tot = {w: sum(c.values()) for w, c in pair.items()}
    total = sum(row_tot.values())
    col_tot = Counter()
    for w, c in pair.items():
        col_tot.update(c)
    cell = ci["cell"]
    w, c = cell["word"], cell["context"]
    ppmi = max(0.0, math.log2((pair[w][c] / total) / ((row_tot[w] / total) * (col_tot[c] / total))))
    checks["ppmi_cell"] = dict(word=w, context=c, count=pair[w][c], total=total,
                               ppmi=ppmi, build=cell["ppmi"],
                               ok=abs(ppmi - cell["ppmi"]) < TOL and pair[w][c] == cell["count"])

    # ---- 2. TF-IDF weight, regex on the raw page ------------------------------------
    tf = ci["tfidf"]
    raw = pages[tf["page"]].lower()
    count = len(re.findall(rf"(?<![a-z]){tf['word']}(?![a-z])", raw))
    df = sum(bool(re.search(rf"(?<![a-z]){tf['word']}(?![a-z])", pages[n].lower())) for n in names)
    value = count / len(tokens[tf["page"]]) * math.log(len(names) / df)
    checks["tfidf"] = dict(page=tf["page"], word=tf["word"], count=count, df=df,
                           length=len(tokens[tf["page"]]), value=value, build=tf["value"],
                           ok=abs(value - tf["value"]) < TOL)

    # ---- 3. Emma Frost's position, end to end ----------------------------------------
    def ppmi_row(word):
        return {ctx: max(0.0, math.log2((k / total) / ((row_tot[word] / total) * (col_tot[ctx] / total))))
                for ctx, k in pair[word].items()}
    vocab = sorted(content)
    col = {v: i for i, v in enumerate(vocab)}

    def unit_vec(word):
        v = np.zeros(len(vocab))
        for ctx, x in ppmi_row(word).items():
            v[col[ctx]] = x
        return v / np.linalg.norm(v)

    probe = ci["probe"]["page"]
    N = len(names)
    dfs = Counter(w for n in names for w in set(tokens[n]) if w in content)
    cnt = Counter(w for w in tokens[probe] if w in content)
    weights = {w: k / len(tokens[probe]) * math.log(N / dfs[w]) for w, k in cnt.items()}
    top = sorted(weights, key=lambda w: -weights[w])[:K]
    char = sum(weights[w] * unit_vec(w) for w in top)
    ax = atlas["axes"]["born_made"]
    axis = (np.mean([unit_vec(w) for w in ax["plus_words"]], axis=0)
            - np.mean([unit_vec(w) for w in ax["minus_words"]], axis=0))
    pos = float(cosine_similarity(char[None, :], axis[None, :])[0, 0])
    checks["position"] = dict(page=probe, value=pos, build=ci["probe"]["raw"],
                              same_fingerprint=top == ci["probe"]["fingerprint"],
                              ok=abs(pos - ci["probe"]["raw"]) < 1e-9)

    # ---- 4. mutant AUC as a Mann-Whitney U ------------------------------------------
    chars = {c["id"]: c for c in atlas["characters"]}
    lead = {n: pages[n].split("\n")[0] for n in names}
    label = np.array(["mutant" in re.findall(r"[a-z]+", lead[n]) or
                      "mutants" in re.findall(r"[a-z]+", lead[n]) for n in names])
    x = np.array([chars[n]["x"] for n in names])
    u = mannwhitneyu(x[label], x[~label]).statistic
    auc = float(u / (label.sum() * (~label).sum()))
    checks["mutant_auc"] = dict(pages=int(label.sum()), value=auc, build=atlas["mutant"]["ppmi"],
                                ok=abs(auc - atlas["mutant"]["ppmi"]) < 0.002)   # x is rounded
                                                                                  # to 3 decimals

    # ---- 5. X-Y rank correlation via pandas ranks ------------------------------------
    y = np.array([chars[n]["y"] for n in names])
    r = float(np.corrcoef(pd.Series(x).rank(), pd.Series(y).rank())[0, 1])
    checks["xy_rho"] = dict(value=r, build=atlas["meta"]["map_xy_rho"],
                            ok=abs(r - atlas["meta"]["map_xy_rho"]) < 0.005)

    # ---- 6. every quote, verbatim -----------------------------------------------------
    quotes = [(c["id"], c["quote"]) for side in atlas["ends"].values()
              for cards in side.values() for c in cards]
    missing = [i for i, q in quotes if not q or q not in pages[i]]
    checks["quotes"] = dict(n=len(quotes), missing=missing, ok=not missing)

    # ---- 7. the lead sentences behind the mutant label -------------------------------
    print("\n7. lead sentences that put a page in the 'mutant' label:")
    sentences = {}
    for n in [n for n, m in zip(names, label) if m]:
        hit = [s for s in re.split(r"(?<=[.!?])\s+", lead[n]) if re.search(r"\bmutants?\b", s)]
        sentences[n] = hit[0]
        print(f"   [{n}] {hit[0][:200]}")
    confirmed = [n for n in sentences if n not in HAND_READ_NOT_A_MUTANT]
    checks["label_by_eye"] = dict(pages=len(sentences), confirmed=len(confirmed),
                                  not_a_mutant=HAND_READ_NOT_A_MUTANT)

    # ---- 8. doubtful pole words ---------------------------------------------------------
    def share(pattern_other, word):
        text = "\n".join(pages.values())
        n_all = len(re.findall(rf"\b{word}\b", text, re.I))
        n_other = len(re.findall(pattern_other, text))
        return dict(uses=n_all, other_sense=n_other, share=n_other / n_all)
    checks["doubtful"] = dict(
        # verb: to star. "(?<!the )" keeps out "staring at the stars in the desert" (and the
        # noun "one of the stars in the team comic"), which a first version counted
        stars=share(r"(?<!the )\bstars (?:in|as|with|alongside|opposite)\b", "stars"),
        # childbirth; a lower bound, since "the birth of their daughter" is not counted
        birth=share(r"\b(?:give|gives|gave|giving|given) birth\b", "birth"),
        # title case: ten are the TV series X-Men: Evolution, one a book title
        evolution=share(r"\bEvolution\b", "evolution"))

    # ---- 9. Wolverine tells two origin stories -----------------------------------------
    wolv = pages["Wolverine_(character)"]
    checks["wolverine"] = dict(mutant=len(re.findall(r"\bmutants?\b", wolv)),
                               weapon_x=len(re.findall(r"\bWeapon X\b", wolv)),
                               adamantium=len(re.findall(r"\badamantium\b", wolv, re.I)),
                               x=chars["Wolverine_(character)"]["x"])

    checks["all_ok"] = all(v["ok"] for v in checks.values() if isinstance(v, dict) and "ok" in v)

    # ---- 10. numbers written into the page match the JSON -------------------------------
    def lookup(root, path):
        v = root
        for p in path.split("."):
            v = v[int(p)] if isinstance(v, list) else v[p]
        return v
    html = PAGE.read_text() if PAGE.exists() else ""
    bad, n_spans = [], 0
    for attr, root in (("data-n", atlas), ("data-c", checks)):
        for m in re.finditer(rf'<span {attr}="([^"]+)"(?: data-d="(\d)")?[^>]*>([^<]*)</span>', html):
            n_spans += 1
            want = fmt(lookup(root, m.group(1)), int(m.group(2) or 0))
            if want != m.group(3):
                bad.append(f"{m.group(1)}: page says {m.group(3)!r}, JSON says {want!r}")
    checks["page_numbers"] = dict(spans=n_spans, mismatches=bad, ok=not bad)

    OUT.write_text(json.dumps(checks, indent=1, ensure_ascii=False))
    print()
    for k, v in checks.items():
        if isinstance(v, dict):
            print(f"{k:14s}", {kk: vv for kk, vv in v.items() if kk not in ("not_a_mutant",)})
    print("all checks ok:", checks["all_ok"] and checks["page_numbers"]["ok"])


if __name__ == "__main__":
    main()
