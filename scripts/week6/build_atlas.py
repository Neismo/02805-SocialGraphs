# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy>=2.0", "scipy>=1.13", "scikit-learn>=1.5", "pandas>=2.2"]
# ///
"""Week 6 go-nuts: draw a map of the Marvel universe from the text, then check it.

Pipeline (every step is a week-6 tool, used the way the course page defines it):
  1. names out    a word that is capitalised in most of its uses is treated as a name
                  (the course's own rule) and dropped, together with English stop words
  2. word vectors PPMI rows from a +-5 token window over all 303 pages (our own vectors,
                  trained on nothing but this corpus)
  3. fingerprint  each page's top-50 words by TF-IDF (tf = count/|d|, idf = ln N/df)
  4. character    TF-IDF-weighted mean of its fingerprint words' unit PPMI rows
  5. axis         mean vector of pole-A words minus mean vector of pole-B words
  6. position     cosine(character, axis), z-scored over the 303 characters

Then the checks: split-half reliability of each axis against a random-word null band,
the same test with every pole word hidden from the fingerprints (so a page cannot score
just by containing the pole words), a second instrument (pretrained GloVe), a ground-truth
label (the lead paragraph calls the character a mutant), drop-one-word robustness,
sensitivity to window and K, and verbatim quotes from the pages at both ends of every
axis we show.

usage (from the repo root):
  uv run scripts/week6/build_atlas.py [--pages data/marvel_pages.zip]
                                      [--glove data/glove-wiki-gigaword-100.gz]
writes docs/week6/atlas.json
"""
import argparse
import gzip
import hashlib
import json
import math
import re
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.stats import spearmanr
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "week6" / "atlas.json"

# ---- parameters (each one is a modelling choice; see the comment) ----------------
WINDOW = 5        # +-5 tokens: the course's Word2Vec example uses window=5
MIN_COUNT = 5     # a word needs >= 5 uses to get a vector (as min_count=5 in the course);
                  # rarer words have too few contexts for a stable PPMI row
K = 50            # fingerprint size: the course's universe map also uses 50 words
SPLITS = 200      # random half/half splits of each pole list for split-half reliability
NULL_AXES = 200   # random-word axes for the null band
NULL_SPLITS = 50  # splits per random axis (fewer: the band needs many axes, not many splits)
NULL_POLE = 8     # words per pole in a random axis (our poles have 6-10 words)
NULL_MIN_USES = 20  # random pole words come from words with >= 20 uses (our pole words
                    # are common words too; very rare words would make the null too noisy)
SEED = 0          # one seed for every random draw, so the numbers on the page reproduce
N_ENDS = 3        # characters quoted at each end of each axis we show
GLOVE_URL = ("https://github.com/piskvorky/gensim-data/releases/download/"
             "glove-wiki-gigaword-100/glove-wiki-gigaword-100.gz")
GLOVE_SHA256 = "4934d4708bf3d65f28fc984dbbfa18af9cbd2505d166a7258a1a957808559b43"

# ---- the candidate axes: word lists written down before we looked at any positions --
# Each is (label of the + end, label of the - end, + words, - words). Words that are not
# in the vocabulary (stop words, "names", or < MIN_COUNT uses) are dropped and reported.
AXES = {
    "born_made": ("born", "made",
                  "mutant mutants mutation genetic inherited birth species evolution",
                  "experiment experiments accident radiation serum exposed laboratory formula chemicals injected"),
    "space_street": ("space", "street",
                     "planet alien space dimension cosmic aliens stars",
                     "street gang crime police neighborhood criminal drug mob"),
    "myth_machine": ("myth", "machine",
                     "god gods goddess demon ancient mythology deity magic",
                     "robot android armor cyborg cybernetic technology computer mechanical"),
    "comedy_grim": ("comedy", "grim",
                    "humor humorous comedic comedy joke jokes funny parody",
                    "violent violence brutal murder death killed revenge torture"),
    "hero_villain": ("hero", "villain",
                     "hero heroes heroic superhero rescue save protect saved",
                     "villain villains evil criminal enemy kill killed murder"),
    "rich_poor": ("rich", "poor",
                  "wealthy billionaire millionaire fortune wealth business company heir",
                  "poor poverty orphan homeless struggling streets orphaned job"),
    "young_old": ("young", "old",
                  "teenager teen teenage student school kid youth child",
                  "old veteran elderly retired aged ancient older age"),
    "team_solo": ("team", "solo",
                  "team members member joined roster recruited teammates lineup",
                  "solo independent vigilante loner own himself herself alone"),
}
MAP_X, MAP_Y, MIRAGE = "born_made", "space_street", "hero_villain"


def load_pages(path):
    """The course's loading snippet: keys are exactly the node ids of the network files."""
    with zipfile.ZipFile(path) as z:
        return {urllib.parse.unquote(n.split("/")[-1][:-4]): z.read(n).decode("utf-8")
                for n in z.namelist() if n.endswith(".txt") and "README" not in n}


def display_name(node_id):
    """'Storm_(Marvel_Comics)' -> 'Storm'; keeps disambiguators that carry meaning."""
    s = node_id.replace("_", " ")
    return re.sub(r" \((character|comics|Marvel Comics|Marvel|Morituri)\)$", "", s)


def unit_rows(M):
    """Scale every row of a sparse matrix to length 1 (all-zero rows stay zero)."""
    norms = np.sqrt(np.asarray(M.multiply(M).sum(axis=1)).ravel())
    norms[norms == 0] = 1
    return sp.diags(1 / norms) @ M


def ppmi_matrix(token_ids, V, window):
    """Word-context PPMI over a +-window, counted inside each page (log base 2, as the course)."""
    rows, cols = [], []
    for ids in token_ids:
        ids = np.asarray(ids)
        for off in range(1, window + 1):          # every pair at distance off, both directions
            a, b = ids[:-off], ids[off:]
            ok = (a >= 0) & (b >= 0)              # -1 marks stop words / names: they hold a
            rows += [a[ok], b[ok]]                # position but are never counted
            cols += [b[ok], a[ok]]
    r, c = np.concatenate(rows), np.concatenate(cols)
    C = sp.csr_matrix((np.ones(len(r)), (r, c)), shape=(V, V))   # duplicates are summed
    total = C.sum()
    pw = np.asarray(C.sum(axis=1)).ravel() / total               # P(w): row totals
    pc = np.asarray(C.sum(axis=0)).ravel() / total               # P(c): column totals
    C = C.tocoo()
    pmi = np.log2((C.data / total) / (pw[C.row] * pc[C.col]))
    keep = pmi > 0                                               # PPMI = max(PMI, 0)
    P = sp.csr_matrix((pmi[keep], (C.row[keep], C.col[keep])), shape=(V, V))
    return P, C.tocsr(), total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", default=str(ROOT / "data" / "marvel_pages.zip"))
    ap.add_argument("--glove", default=str(ROOT / "data" / "glove-wiki-gigaword-100.gz"))
    args = ap.parse_args()
    rng = np.random.default_rng(SEED)

    # ---- corpus --------------------------------------------------------------------
    pages = load_pages(args.pages)
    names = sorted(pages)
    nodes = pd.read_csv(ROOT / "docs/data/week1_nodes.tsv", sep="\t", comment="#", quoting=3)
    edges = pd.read_csv(ROOT / "docs/data/week1_edges.tsv", sep="\t", comment="#",
                        names=["source", "target"])
    assert set(nodes.node_id) == set(names), "text and network must cover the same 303 pages"
    in_deg = Counter(edges.target)      # only used to size the dots and pick famous labels

    # the course's name rule: capitalised in more than half of its uses -> a name
    seen, capital = Counter(), Counter()
    for text in pages.values():
        for w in re.findall(r"[A-Za-z]+", text):
            seen[w.lower()] += 1
            capital[w.lower()] += w[0].isupper()
    proper = {w for w in seen if capital[w] > seen[w] / 2}

    toks = {n: re.findall(r"[a-z]{2,}", pages[n].lower()) for n in names}   # letters only
    uses = Counter(w for t in toks.values() for w in t)
    vocab = sorted(w for w, c in uses.items()
                   if c >= MIN_COUNT and w not in ENGLISH_STOP_WORDS and w not in proper)
    ix = {w: i for i, w in enumerate(vocab)}
    V = len(vocab)
    token_ids = [[ix.get(w, -1) for w in toks[n]] for n in names]
    print(f"{len(names)} pages, {sum(map(len, toks.values()))} tokens, "
          f"{len(proper)} name types, vocabulary {V}")

    # ---- TF-IDF fingerprints (course definition) ----------------------------------
    N = len(names)
    df = Counter(w for n in names for w in set(toks[n]) if w in ix)
    tfidf = {}
    for n in names:
        counts = Counter(w for w in toks[n] if w in ix)
        length = len(toks[n])                    # |d| = all tokens on the page
        tfidf[n] = {w: (c / length) * math.log(N / df[w]) for w, c in counts.items()}
    fingerprint = {n: sorted(tfidf[n].items(), key=lambda kv: -kv[1])[:K] for n in names}

    def weight_matrix(k=K, hide=()):
        """303 x V sparse matrix holding each page's top-k TF-IDF weights."""
        r, c, v = [], [], []
        for i, n in enumerate(names):
            top = [(w, s) for w, s in sorted(tfidf[n].items(), key=lambda kv: -kv[1])
                   if w not in hide][:k]
            for w, s in top:
                r.append(i); c.append(ix[w]); v.append(s)
        return sp.csr_matrix((v, (r, c)), shape=(N, V))

    # ---- instrument 1: our own PPMI vectors ----------------------------------------
    P, C, total = ppmi_matrix(token_ids, V, WINDOW)
    E_ppmi = unit_rows(P).tocsr()
    print(f"PPMI: {C.nnz} non-zero co-occurrence cells, {P.nnz} positive")

    # ---- instrument 2: pretrained GloVe (Wikipedia + Gigaword news, 6B tokens) -----
    gpath = Path(args.glove)
    if not gpath.exists():
        gpath.parent.mkdir(parents=True, exist_ok=True)
        print("downloading GloVe (128 MB) ...")
        urllib.request.urlretrieve(GLOVE_URL, gpath)
    assert hashlib.sha256(gpath.read_bytes()).hexdigest() == GLOVE_SHA256, "GloVe file changed"
    Gd = np.zeros((V, 100))
    with gzip.open(gpath, "rt", encoding="utf-8") as f:
        next(f)                                   # header line: "400000 100"
        for line in f:
            w, rest = line.split(" ", 1)
            if w in ix:
                Gd[ix[w]] = np.array(rest.split(), dtype=float)
    in_glove = np.abs(Gd).sum(axis=1) > 0
    E_glove = sp.csr_matrix(Gd / np.maximum(np.linalg.norm(Gd, axis=1, keepdims=True), 1e-12))
    print(f"GloVe covers {in_glove.sum()} of {V} vocabulary words")

    def char_vectors(E, Wm):
        """TF-IDF-weighted mean of unit word vectors, then unit length (dense 303 x dim)."""
        M = np.asarray((Wm @ E).todense())
        return M / np.linalg.norm(M, axis=1, keepdims=True)

    def axis_vec(E, a_words, b_words):
        a = np.asarray(E[[ix[w] for w in a_words]].mean(axis=0)).ravel()
        b = np.asarray(E[[ix[w] for w in b_words]].mean(axis=0)).ravel()
        d = a - b
        return d / np.linalg.norm(d)

    def positions(CV, E, a_words, b_words):
        return CV @ axis_vec(E, a_words, b_words)      # = cosine: both have length 1

    def z(s):
        return (s - s.mean()) / s.std()                # population SD, as the course map

    def rho(a, b):
        return float(spearmanr(a, b)[0])

    def split_half(CV, E, a_words, b_words, n_splits):
        """Split each pole list in two at random; how well do the two half-axes agree?"""
        out = []
        for _ in range(n_splits):
            a, b = rng.permutation(a_words), rng.permutation(b_words)
            ha, hb = len(a) // 2, len(b) // 2
            out.append(rho(positions(CV, E, a[:ha], b[:hb]), positions(CV, E, a[ha:], b[hb:])))
        return np.array(out)

    W50 = weight_matrix()
    CV_p, CV_g = char_vectors(E_ppmi, W50), char_vectors(E_glove, W50)

    # ---- the axes -------------------------------------------------------------------
    axes = {}
    for key, (la, lb, wa, wb) in AXES.items():
        a_all, b_all = wa.split(), wb.split()
        usable = lambda w: w in ix and in_glove[ix[w]]       # need a vector in both instruments
        a_words, b_words = [w for w in a_all if usable(w)], [w for w in b_all if usable(w)]
        why = {}
        for w in a_all + b_all:
            if not usable(w):
                why[w] = ("stop word" if w in ENGLISH_STOP_WORDS else
                          "treated as a name" if w in proper else
                          f"only {uses[w]} uses" if uses[w] < MIN_COUNT else "not in GloVe")
        sp_ppmi = positions(CV_p, E_ppmi, a_words, b_words)
        sp_glove = positions(CV_g, E_glove, a_words, b_words)
        sh_p = split_half(CV_p, E_ppmi, a_words, b_words, SPLITS)
        sh_g = split_half(CV_g, E_glove, a_words, b_words, SPLITS)
        axes[key] = dict(plus=la, minus=lb, plus_words=a_words, minus_words=b_words, dropped=why,
                         raw=sp_ppmi, z=z(sp_ppmi), glove_z=z(sp_glove),
                         split_half=float(np.median(sh_p)),
                         split_half_lo=float(np.percentile(sh_p, 5)),
                         split_half_hi=float(np.percentile(sh_p, 95)),
                         glove_split_half=float(np.median(sh_g)),
                         glove_agreement=rho(sp_ppmi, sp_glove))
        print(f"{key:13s} split-half {axes[key]['split_half']:.2f}  GloVe split-half "
              f"{axes[key]['glove_split_half']:.2f}  PPMI~GloVe {axes[key]['glove_agreement']:.2f}"
              f"  dropped {why}")

    # ---- null band: axes made of random words ---------------------------------------
    pool = [w for w in vocab if uses[w] >= NULL_MIN_USES and in_glove[ix[w]]]
    null_sh, null_agree = [], []
    for _ in range(NULL_AXES):
        a = list(rng.choice(pool, NULL_POLE, replace=False))
        b = list(rng.choice([w for w in pool if w not in a], NULL_POLE, replace=False))
        null_sh.append(np.median(split_half(CV_p, E_ppmi, a, b, NULL_SPLITS)))
        null_agree.append(rho(positions(CV_p, E_ppmi, a, b), positions(CV_g, E_glove, a, b)))
    null = dict(pool=len(pool),
                split_half=[float(np.percentile(null_sh, q)) for q in (5, 50, 95)],
                agreement=[float(np.percentile(null_agree, q)) for q in (5, 50, 95)])
    print("null split-half 5/50/95:", np.round(null["split_half"], 2),
          " null PPMI~GloVe:", np.round(null["agreement"], 2))
    for a in axes.values():
        a["verdict"] = "charted" if a["split_half"] > null["split_half"][2] else "mirage"
        a["glove_confirms"] = a["glove_agreement"] > null["agreement"][2]

    # ---- ground truth for the born end: does the lead paragraph call them a mutant? --
    # lower-case 'mutant'/'mutants' only, so comic titles such as *New Mutants* do not count
    lead = {n: pages[n].split("\n")[0] for n in names}
    is_mutant = np.array([bool(re.search(r"\bmutants?\b", lead[n])) for n in names])
    naive = np.array(["mutant" in lead[n].lower() for n in names])
    ax = axes[MAP_X]
    hide = set(ax["plus_words"] + ax["minus_words"])
    W_hidden = weight_matrix(hide=hide)
    auc = dict(
        label_pages=int(is_mutant.sum()), naive_pages=int(naive.sum()),
        title_only=[display_name(n) for n, a, b in zip(names, naive, is_mutant) if a and not b],
        label_list=[display_name(n) for n, m in zip(names, is_mutant) if m],
        ppmi=float(roc_auc_score(is_mutant, ax["raw"])),
        glove=float(roc_auc_score(is_mutant, ax["glove_z"])),
        ppmi_hidden=float(roc_auc_score(is_mutant, positions(
            char_vectors(E_ppmi, W_hidden), E_ppmi, ax["plus_words"], ax["minus_words"]))),
        glove_hidden=float(roc_auc_score(is_mutant, positions(
            char_vectors(E_glove, W_hidden), E_glove, ax["plus_words"], ax["minus_words"]))),
    )
    # with the pole words hidden, which fingerprint words still carry the labelled pages east?
    # contribution of a word to a page = its TF-IDF weight x cos(word vector, axis); we rank
    # words by (mean contribution over the labelled pages) - (mean over the other pages)
    cos_axis = np.asarray(E_ppmi @ axis_vec(E_ppmi, ax["plus_words"], ax["minus_words"])).ravel()
    contrib = W_hidden.multiply(cos_axis[None, :]).tocsr()
    lab_i, rest_i = np.where(is_mutant)[0], np.where(~is_mutant)[0]
    gap = (np.asarray(contrib[lab_i].mean(axis=0)).ravel()
           - np.asarray(contrib[rest_i].mean(axis=0)).ravel())
    auc["hidden_pull"] = [vocab[j] for j in np.argsort(-gap)[:8]]
    print("mutant label:", auc)

    # ---- drop-one-word robustness for the two map axes and the mirage ---------------
    drop_one = {}
    for key in (MAP_X, MAP_Y, MIRAGE):
        a_w, b_w, base = axes[key]["plus_words"], axes[key]["minus_words"], axes[key]["raw"]
        drop_one[key] = {w: rho(base, positions(CV_p, E_ppmi, [x for x in a_w if x != w],
                                                [x for x in b_w if x != w]))
                         for w in a_w + b_w}
    # three words whose concordance lines (read in check_atlas.py) mostly carry another
    # sense: 'stars' ("guest stars in"), 'birth' ("gave birth"), 'evolution' (X-Men: Evolution)
    doubtful = {MAP_X: ["birth", "evolution"], MAP_Y: ["stars"]}
    without_doubtful = {}
    for key, ws in doubtful.items():
        a_w = [w for w in axes[key]["plus_words"] if w not in ws]
        b_w = [w for w in axes[key]["minus_words"] if w not in ws]
        s = positions(CV_p, E_ppmi, a_w, b_w)
        without_doubtful[key] = dict(words=ws, rho=rho(axes[key]["raw"], s),
                                     split_half=float(np.median(split_half(CV_p, E_ppmi, a_w, b_w, SPLITS))))

    # ---- sensitivity: other windows and fingerprint sizes ---------------------------
    sensitivity = []
    for win in (2, 5, 10):
        E_w = E_ppmi if win == WINDOW else unit_rows(ppmi_matrix(token_ids, V, win)[0]).tocsr()
        for k in (25, 50, 100):
            CV = char_vectors(E_w, weight_matrix(k=k))
            row = dict(window=win, k=k)
            for key in (MAP_X, MAP_Y, MIRAGE):
                a_w, b_w = axes[key]["plus_words"], axes[key]["minus_words"]
                row[key] = dict(rho_default=rho(axes[key]["raw"], positions(CV, E_w, a_w, b_w)),
                                split_half=float(np.median(split_half(CV, E_w, a_w, b_w, 50))))
            sensitivity.append(row)
            print("sensitivity", win, k, {k2: round(v["split_half"], 2) for k2, v in row.items()
                                          if isinstance(v, dict)})

    # ---- circularity check: hide each bearing's pole words from every fingerprint ----
    # A page whose fingerprint contains 'mutant' scores high on any half-bearing that
    # contains 'mutant', so the split-half test could partly measure "which pages contain the
    # pole words". Here the pole words are dropped from every fingerprint (each top-K list is
    # refilled with the next words) before the split-half test, for our eight bearings and
    # for a fresh set of random-word bearings (each with its own words hidden). Run after the
    # numbers above so that adding it did not change their random draws.
    for key, a in axes.items():
        Wh = weight_matrix(hide=set(a["plus_words"] + a["minus_words"]))
        a["split_half_hidden"] = float(np.median(split_half(
            char_vectors(E_ppmi, Wh), E_ppmi, a["plus_words"], a["minus_words"], SPLITS)))
    null_hidden = []
    for _ in range(NULL_AXES):
        a = list(rng.choice(pool, NULL_POLE, replace=False))
        b = list(rng.choice([w for w in pool if w not in a], NULL_POLE, replace=False))
        Wh = weight_matrix(hide=set(a + b))
        null_hidden.append(np.median(split_half(char_vectors(E_ppmi, Wh), E_ppmi, a, b, NULL_SPLITS)))
    null["split_half_hidden"] = [float(np.percentile(null_hidden, q)) for q in (5, 50, 95)]
    print("pole words hidden: split-half", {k: round(a["split_half_hidden"], 2) for k, a in axes.items()},
          " null 5/50/95:", np.round(null["split_half_hidden"], 2))

    # ---- pull words, ends, and verbatim quotes --------------------------------------
    def pulls(key, i, n_words=4):
        """Fingerprint words contributing most toward each end: weight x cos(word, axis)."""
        a_w, b_w = axes[key]["plus_words"], axes[key]["minus_words"]
        d = axis_vec(E_ppmi, a_w, b_w)
        contrib = sorted(((s * float((E_ppmi[ix[w]] @ d)[0]), w) for w, s in fingerprint[names[i]]))
        return ([w for c, w in contrib[::-1][:n_words] if c > 0],
                [w for c, w in contrib[:n_words] if c < 0])

    def quote(name, word):
        """First sentence on the page that uses the word (lower-case use preferred)."""
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", pages[name]) if s.strip()]
        for flags in (0, re.I):
            for s in sentences:
                if re.search(rf"\b{word}\b", s, flags) and len(s) <= 320:
                    return s
        for s in sentences:                             # long sentence: cut around the word
            m = re.search(rf"\b{word}\b", s, re.I)
            if m:
                return s[max(0, m.start() - 140): m.end() + 140].strip()
        return None

    def end_cards(key, side, n_cards):
        order = np.argsort(axes[key]["raw"])
        idx = order[::-1][:n_cards] if side == "plus" else order[:n_cards]
        cards = []
        for i in idx:
            p_plus, p_minus = pulls(key, i)
            words = p_plus if side == "plus" else p_minus
            cards.append(dict(id=names[i], name=display_name(names[i]),
                              z=round(float(axes[key]["z"][i]), 2), word=words[0],
                              pulls=words, quote=quote(names[i], words[0])))
        return cards

    ends = {key: {side: end_cards(key, side, N_ENDS) for side in ("plus", "minus")}
            for key in (MAP_X, MAP_Y, MIRAGE)}
    # comedy <-> grim passes the split-half test; its comedy end is shown so the reader can
    # see what fills it after the first few genuinely comic characters
    ends["comedy_grim"] = {"plus": end_cards("comedy_grim", "plus", 8)}

    # ---- the mirage's suspect: Wikipedia's lead template "X is a superhero appearing in" --
    first_sentence = {n: re.split(r"(?<=[.!?])\s+", lead[n])[0] for n in names}
    template = np.array([bool(re.search(r"\bis an? (fictional )?(\w+ )?superhero\b", first_sentence[n]))
                         for n in names])
    template_auc = dict(pages=int(template.sum()),
                        **{key: float(roc_auc_score(template, axes[key]["raw"]))
                           for key in (MAP_X, MAP_Y, MIRAGE)})
    print("template 'is a superhero' AUC:", template_auc)

    # ---- the word 'mutant' as each instrument sees it (neighbours within our vocabulary) -
    def neighbours(E, word, n=8):
        sims = np.asarray((E @ E[ix[word]].T).todense()).ravel()
        return [vocab[j] for j in np.argsort(-sims) if vocab[j] != word][:n]
    mutant_neighbours = dict(ppmi=neighbours(E_ppmi, "mutant"), glove=neighbours(E_glove, "mutant"))
    print("neighbours of 'mutant':", mutant_neighbours)

    # ---- one PPMI cell and one TF-IDF value, stored so check_atlas.py can redo them --
    w1, w2 = "gamma", "radiation"
    cell = dict(word=w1, context=w2, count=float(C[ix[w1], ix[w2]]),
                row_total=float(C[ix[w1]].sum()), col_total=float(C[:, ix[w2]].sum()),
                total=float(total), ppmi=float(P[ix[w1], ix[w2]]))
    tf_check = dict(page="Isaiah_Bradley", word="serum",
                    value=tfidf["Isaiah_Bradley"]["serum"], df=df["serum"],
                    count=Counter(toks["Isaiah_Bradley"])["serum"],
                    length=len(toks["Isaiah_Bradley"]))
    probe = "Emma_Frost"
    probe_check = dict(page=probe, raw=float(axes[MAP_X]["raw"][names.index(probe)]),
                       fingerprint=[w for w, _ in fingerprint[probe]])

    # ---- characters for the map -------------------------------------------------------
    chars = []
    for i, n in enumerate(names):
        px, mx = pulls(MAP_X, i, 3)
        py, my = pulls(MAP_Y, i, 3)
        pm, mm = pulls(MIRAGE, i, 3)
        chars.append(dict(id=n, name=display_name(n), deg=int(in_deg.get(n, 0)),
                          mutant=bool(is_mutant[i]),
                          x=round(float(axes[MAP_X]["z"][i]), 3),
                          y=round(float(axes[MAP_Y]["z"][i]), 3),
                          m=round(float(axes[MIRAGE]["z"][i]), 3),
                          px=[px, mx], py=[py, my], pm=[pm, mm],
                          words=[w for w, _ in fingerprint[n][:6]]))

    out = dict(
        meta=dict(pages=N, tokens=int(sum(map(len, toks.values()))), name_types=len(proper),
                  vocab=V, window=WINDOW, min_count=MIN_COUNT, k=K, splits=SPLITS,
                  null_axes=NULL_AXES, null_pole=NULL_POLE, seed=SEED,
                  ppmi_cells=int(P.nnz), glove_coverage=int(in_glove.sum()),
                  map_xy_rho=rho(axes[MAP_X]["raw"], axes[MAP_Y]["raw"]),
                  names_eaten=[w for w in ("war", "young", "universe", "soldier", "city", "dark")
                               if w in proper]),
        axes={k: {f: (v if not isinstance(v, np.ndarray) else None) for f, v in a.items()
                  if f not in ("raw", "z", "glove_z")} for k, a in axes.items()},
        null=null, mutant=auc, drop_one=drop_one, without_doubtful=without_doubtful,
        sensitivity=sensitivity, ends=ends, template=template_auc,
        mutant_neighbours=mutant_neighbours,
        # how much each candidate bearing repeats the two we charted (Spearman)
        overlap={k: dict(x=rho(a["raw"], axes[MAP_X]["raw"]), y=rho(a["raw"], axes[MAP_Y]["raw"]))
                 for k, a in axes.items()},
        # page-ready summaries of the robustness checks above
        summary={key: dict(drop_one_min=min(drop_one[key].values()),
                           drop_one_word=min(drop_one[key], key=drop_one[key].get),
                           sens_min=min(r[key]["split_half"] for r in sensitivity),
                           sens_max=max(r[key]["split_half"] for r in sensitivity),
                           sens_rho_min=min(r[key]["rho_default"] for r in sensitivity))
                 for key in (MAP_X, MAP_Y, MIRAGE)},
        checks_input=dict(cell=cell, tfidf=tf_check, probe=probe_check),
        characters=chars,
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} kB)")


if __name__ == "__main__":
    main()
