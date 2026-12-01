# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = [
#     "networkx==3.7",
#     "pandas==3.1.2",
#     "numpy==2.5.5",
#     "scikit-learn==1.9.1",
#     "infomap==2.16.1",
# ]
# ///
"""Week 4 go-nuts: which department does each philosopher really work in?

Two "consultants" draw the org chart of the philosophers network:
  * Louvain (networkx), maximising modularity Q, run with 10 seeds;
  * Infomap (map equation, random walker), run with 10 seeds.
We compare the 20 org charts with NMI, check both against a shuffled-network null,
and score every philosopher by how often the other runs keep them in their department.

Run from the repo root:   uv run scripts/week4/analyze.py
Writes:                   docs/week4/week4.json   (every number the page shows)

All numbers on the page come from this file's output; nothing is typed by hand.
"""

import collections
import hashlib
import itertools
import json
import math
import urllib.request
import warnings
from pathlib import Path

import networkx as nx
import numpy as np
import pandas as pd
from infomap import Infomap
from sklearn.metrics import normalized_mutual_info_score

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "data"  # gitignored local copy of the course TSVs (downloaded if missing)
OUT = REPO / "docs" / "week4" / "week4.json"

COURSE_DATA = "https://sunelehmann.com/socialgraphs2026-web/data/"
# SHA-1 of the frozen 2026-09-15 snapshot, so we know we computed on the class's data.
FILES = {
    "week4_philosophers_nodes.tsv": "3f9f89d432f1892bb96275e8c5ce032276851b83",
    "week4_philosophers_edges.tsv": "07673e96a14f09e58fcd3ea9729345c42e863d85",
}

LOUVAIN_SEEDS = list(range(10))  # seed = order in which phase 1 visits the nodes
LOUVAIN_RESOLUTION = 1.0  # gamma = 1: plain Newman-Girvan modularity (networkx default)
INFOMAP_SEEDS = list(range(1, 11))  # Infomap refuses seed 0, so 1..10
INFOMAP_TRIALS = 1  # one attempt per run, like one Louvain run per seed (Infomap default)
INFOMAP_TRIALS_ROBUST = 10  # robustness check only: best of 10 attempts per run
N_SHUFFLES = 20  # degree-preserving null networks
SWAPS_PER_EDGE = 10  # double-edge swaps per link, enough to forget the original wiring


# --------------------------------------------------------------------------- load
def fetch_data():
    DATA.mkdir(exist_ok=True)
    for name, sha in FILES.items():
        path = DATA / name
        if not path.exists():
            print(f"downloading {name}")
            urllib.request.urlretrieve(COURSE_DATA + name, path)
        got = hashlib.sha1(path.read_bytes()).hexdigest()
        assert got == sha, f"{name}: sha1 {got} is not the course snapshot"
    return DATA / "week4_philosophers_nodes.tsv", DATA / "week4_philosophers_edges.tsv"


def load():
    nodes_path, edges_path = fetch_data()
    # the data page's loading snippet: QUOTE_NONE because blurbs contain quotes
    nodes = pd.read_csv(nodes_path, sep="\t", comment="#", quoting=3)
    edges = pd.read_csv(edges_path, sep="\t", comment="#", quoting=3)
    # Undirected, as the course does it: sum the two directions into one weight.
    # Add every node first so isolates are not silently lost.
    G = nx.Graph()
    G.add_nodes_from(nodes.node_id)
    for s, t, w in edges.itertuples(index=False):
        if G.has_edge(s, t):
            G[s][t]["weight"] += w
        else:
            G.add_edge(s, t, weight=w)
    return nodes, edges, G


# ------------------------------------------------------------ independent checks
def modularity_by_hand(H, labels, order):
    """Per-community formula from the week page: Q = sum_c [l_c/m - (d_c/2m)^2]."""
    m = H.number_of_edges()
    lab = dict(zip(order, labels))
    inside = collections.Counter()
    degsum = collections.Counter()
    for u, v in H.edges():
        if lab[u] == lab[v]:
            inside[lab[u]] += 1
    for n, k in H.degree():
        degsum[lab[n]] += k
    return sum(inside[c] / m - (degsum[c] / (2 * m)) ** 2 for c in degsum)


def nmi_by_hand(a, b):
    """NMI = 2I / (H1 + H2), written out from the week page's formula."""
    n = len(a)
    nx_, ny_ = collections.Counter(a), collections.Counter(b)
    nxy = collections.Counter(zip(a, b))
    I = sum(c / n * math.log(n * c / (nx_[x] * ny_[y])) for (x, y), c in nxy.items())
    H1 = -sum(c / n * math.log(c / n) for c in nx_.values())
    H2 = -sum(c / n * math.log(c / n) for c in ny_.values())
    return 2 * I / (H1 + H2)


def map_equation_by_hand(H, labels, order):
    """Two-level map equation for an undirected, unweighted network (in bits).

    Visit rate of node a: p_a = k_a / 2m. Exit rate of module i: q_i = (links
    leaving i) / 2m. L = q log q - 2 sum q_i log q_i - sum p_a log p_a
                        + sum (q_i + p_i) log (q_i + p_i), with p_i = sum of p_a in i.
    """
    m2 = 2 * H.number_of_edges()
    lab = dict(zip(order, labels))
    exit_ = collections.Counter()
    for u, v in H.edges():
        if lab[u] != lab[v]:
            exit_[lab[u]] += 1 / m2
            exit_[lab[v]] += 1 / m2
    p_mod = collections.Counter()
    plogp_nodes = 0.0
    for n, k in H.degree():
        p = k / m2
        p_mod[lab[n]] += p
        plogp_nodes += p * math.log2(p)
    q = sum(exit_.values())
    f = lambda x: x * math.log2(x) if x > 0 else 0.0
    return (f(q) - 2 * sum(f(x) for x in exit_.values()) - plogp_nodes
            + sum(f(exit_[c] + p_mod[c]) for c in p_mod))


# ------------------------------------------------------------------ the methods
def louvain(H, seed, order, idx):
    comms = nx.community.louvain_communities(
        H, weight=None, resolution=LOUVAIN_RESOLUTION, seed=seed)  # weight=None: unweighted
    lab = np.empty(len(order), int)
    for c, members in enumerate(comms):
        for n in members:
            lab[idx[n]] = c
    return lab, comms


def infomap(H, seed, order, idx, trials=INFOMAP_TRIALS):
    # two_level: one layer of modules (comparable to a Louvain partition).
    # add_link without weights and without directed=True: undirected, unweighted.
    im = Infomap(silent=True, two_level=True, seed=seed, num_trials=trials)
    for u, v in H.edges():
        im.add_link(idx[u], idx[v])
    res = im.run()
    modules = res.modules()  # node id -> module id
    lab = np.array([modules[i] for i in range(len(order))])
    return lab, res


def nmi(a, b):
    # sklearn's default (arithmetic mean normalisation) is exactly 2I/(H1+H2)
    return float(normalized_mutual_info_score(a, b))


def medoid(runs):
    """The run with the highest mean NMI to the other runs: the most typical one."""
    M = np.array([[nmi(a, b) for b in runs] for a in runs])
    np.fill_diagonal(M, np.nan)
    return int(np.nanargmax(np.nanmean(M, axis=1))), np.nanmean(M, axis=1)


def home_room(ref_labels):
    """The reference department that holds most of these people, or None when two
    departments tie for most: then the group has no single home. (Without this rule the
    tie goes to whichever department Counter happens to see first, i.e. that of the
    alphabetically first member: an arbitrary choice that moves a handful of
    philosophers in or out of "kept". main() prints how many groups tie.)"""
    (top, n_top), *rest = collections.Counter(ref_labels).most_common(2)
    return None if rest and rest[0][1] == n_top else top


def map_to_reference(lab, ref):
    """Rename every group of a run after the reference department most of its members
    sit in (majority vote). A finer group nested in one department gets its name; a group
    split evenly between two departments gets no name (-1), so nobody in it is "kept"."""
    out = np.full(len(ref), -1)
    for c in np.unique(lab):
        members = lab == c
        home = home_room(ref[members])
        if home is not None:
            out[members] = home
    return out


def shuffled(H, seed):
    R = H.copy()
    nx.double_edge_swap(R, nswap=SWAPS_PER_EDGE * R.number_of_edges(),
                        max_tries=10**8, seed=seed)
    return R


# Our reading of each department, anchored to a member so a different partition can
# never silently move a name onto the wrong group (the trap from our week-1 script).
# These names are interpretations, not outputs of Louvain; the page shows the members.
DEPT_NAMES = [  # (anchor member, our reading, short label for tight spots)
    ("Aristotle", "Greek & Roman antiquity", "Antiquity"),
    ("Thomas_Aquinas", "Christian thought", "Christian"),
    ("Avicenna", "Islamic & Jewish philosophy", "Islamic & Jewish"),
    ("Confucius", "Chinese philosophy", "Chinese"),
    ("The_Buddha", "Indian philosophy", "Indian"),
    ("René_Descartes", "Early modern & Enlightenment", "Early modern"),
    ("Immanuel_Kant", "German philosophy", "German"),
    ("Bertrand_Russell", "The turn of the 20th century", "Turn of 20th c."),
    ("Władysław_Tatarkiewicz", "Polish philosophy", "Polish"),
    ("Jules_Lequier", "Two Frenchmen called Jules", "The Juleses"),
]
# Same for the Infomap teams we discuss on the page (read from their member lists).
TEAM_NAMES = [
    ("Immanuel_Kant", "From Kant to Wittgenstein"),
    ("Aristotle", "Antiquity"),
    ("Thomas_Aquinas", "Christian thought"),
    ("John_Locke", "Enlightenment"),
    ("Confucius", "Chinese philosophy"),
    ("The_Buddha", "Indian philosophy"),
    ("Avicenna", "Islamic philosophy"),
    ("Maimonides", "Jewish philosophy"),
    # 34 of its 76 are on the 18th-century list (Bentham, Dugald Stewart, James Mill),
    # plus Comte and Emerson, so not "Victorian Britain": named after two of its hubs.
    ("John_Stuart_Mill", "From Bentham to Darwin"),
    # Pico, Cusa, Bruno, Ficino and Paracelsus sit here next to Galileo and Kepler.
    ("Galileo_Galilei", "Renaissance & Scientific Revolution"),
    ("Pietro_Pomponazzi", "Averroes & the Paduan Aristotelians"),
    ("Karl_Marx", "Marx & the socialists"),
    ("Martin_Luther", "Reformation & late scholastics"),
    ("Leo_Tolstoy", "Russian thought"),
    ("Kazimierz_Twardowski", "Polish philosophy"),
    ("Madhvacharya", "Dvaita Vedanta"),
    ("Victor_Cousin", "19th-century French philosophy"),
    ("Hans_Kelsen", "Philosophy of law"),
]


def name_groups(lab, order, deg, anchors):
    names = {}
    for anchor, label, *_ in anchors:
        if anchor in order:
            c = lab[order.index(anchor)]
            assert c not in names, f"two anchors in one group: {label} / {names[c]}"
            names[c] = label
    return names


def fmt(x, d=3):
    return f"{x:.{d}f}"


def main():
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    nodes, edges, G = load()
    out = {"checks": []}

    def check(what, ours, reference, ok, how):
        out["checks"].append({"what": what, "ours": ours, "reference": reference,
                              "ok": bool(ok), "how": how})
        print(f"[{'ok' if ok else 'DIFF'}] {what}: ours {ours} | ref {reference}")

    # ---------------------------------------------------------- data sanity
    H = G.subgraph(max(nx.connected_components(G), key=len)).copy()
    w = edges.weight
    both = [d["weight"] for _, _, d in G.edges(data=True)]
    counts = (len(nodes), len(edges), int((w == 1).sum()), int(w.max()), int(max(both)),
              H.number_of_nodes(), H.number_of_edges())
    check("Data: nodes, edges, weight-1 edges, max weight, max summed weight, giant component",
          ", ".join(f"{c:,}" for c in counts),
          "1,444, 11,135, 8,186, 18, 24, 1,374 / 9,139 (data README)",
          counts == (1444, 11135, 8186, 18, 24, 1374, 9139),
          "Counted from the TSVs after checking their SHA-1 against the course files.")

    order = sorted(H.nodes())  # fixed node order, so label arrays line up across runs
    idx = {n: i for i, n in enumerate(order)}
    deg = np.array([H.degree(n) for n in order])
    m = H.number_of_edges()

    # ---------------------------------------------------------- Louvain x10
    L, L_comms, L_q = [], [], []
    q_diff = 0.0
    disconnected = 0
    for s in LOUVAIN_SEEDS:
        lab, comms = louvain(H, s, order, idx)
        q = nx.community.modularity(H, comms, weight=None)
        q_diff = max(q_diff, abs(q - modularity_by_hand(H, lab, order)))
        disconnected += sum(not nx.is_connected(H.subgraph(c)) for c in comms)
        L.append(lab); L_comms.append(comms); L_q.append(q)
    L_k = [len(c) for c in L_comms]
    print("Louvain Q", np.round(L_q, 4), "k", L_k)

    # ---------------------------------------------------------- Infomap x10
    I, I_res = [], []
    cl_diff = 0.0
    for s in INFOMAP_SEEDS:
        lab, res = infomap(H, s, order, idx)
        cl_diff = max(cl_diff, abs(res.codelength - map_equation_by_hand(H, lab, order)))
        I.append(lab); I_res.append(res)
    I_k = [int(r.num_top_modules) for r in I_res]
    I_q = [modularity_by_hand(H, lab, order) for lab in I]
    I_savings = [float(r.relative_codelength_savings) for r in I_res]
    print("Infomap modules", I_k, "codelength", [round(r.codelength, 4) for r in I_res])

    # ---------------------------------------------------------- agreement (NMI)
    LL = [nmi(L[a], L[b]) for a, b in itertools.combinations(range(10), 2)]
    II = [nmi(I[a], I[b]) for a, b in itertools.combinations(range(10), 2)]
    LI = [nmi(a, b) for a in L for b in I]
    allpairs = [(a, b) for a, b in itertools.combinations(L + I, 2)]
    nmi_diff = max(abs(nmi(a, b) - nmi_by_hand(list(a), list(b))) for a, b in allpairs)

    # robustness: Infomap allowed 10 attempts per run (keeps the shortest code)
    I10 = [infomap(H, s, order, idx, trials=INFOMAP_TRIALS_ROBUST)[0] for s in INFOMAP_SEEDS]
    II10 = [nmi(I10[a], I10[b]) for a, b in itertools.combinations(range(10), 2)]
    LI10 = [nmi(a, b) for a in L for b in I10]

    # ---------------------------------------------------------- reference charts
    l_ref, l_mean = medoid(L)
    i_ref, i_mean = medoid(I)
    ref, iref = L[l_ref], I[i_ref]
    dept_names = name_groups(ref, order, deg, DEPT_NAMES)
    team_names = name_groups(iref, order, deg, TEAM_NAMES)
    assert len(dept_names) == len(set(ref)), "every reference department needs a name"
    dept_short = {ref[idx[a]]: short for a, _, short in DEPT_NAMES}

    # how much of the Louvain-Infomap NMI gap is just granularity? If Infomap's teams
    # were exactly Louvain's departments cut into pieces (the meet of the two), NMI
    # could still only reach this:
    meet = np.unique(np.stack([ref, iref]), axis=1, return_inverse=True)[1].ravel()
    nmi_ceiling = nmi(ref, meet)

    # ---------------------------------------------------------- desk security
    others_L = [L[k] for k in range(10) if k != l_ref]  # the 9 other Louvain runs
    stay_L = np.sum([map_to_reference(lab, ref) == ref for lab in others_L], axis=0)
    stay_I = np.sum([map_to_reference(lab, ref) == ref for lab in I], axis=0)
    security = stay_L + stay_I  # out of 19 other runs
    n_runs = len(others_L) + len(I)
    # robustness: the same count with the ten-attempt Infomap runs (I10, computed above)
    stay_I10 = np.sum([map_to_reference(lab, ref) == ref for lab in I10], axis=0)
    sec_all_10 = int((stay_L + stay_I10 == n_runs).sum())
    n_ties = sum(home_room(ref[lab == c]) is None for lab in others_L + I for c in np.unique(lab))
    print("groups in the 19 other runs split evenly between two reference departments:", n_ties)
    # share of each philosopher's links that stay inside their reference department
    lab_of = dict(zip(order, ref))
    in_share = np.array([sum(lab_of[v] == lab_of[n] for v in H[n]) / H.degree(n) for n in order])
    team_home = {t: home_room(ref[iref == t]) for t in np.unique(iref)}  # None = tied
    nested = np.array([team_home[iref[i]] == ref[i] for i in range(len(order))])

    # ---------------------------------------------------------- null model
    null_q, null_savings, null_giant, null_k = [], [], [], []
    for k in range(N_SHUFFLES):
        R = shuffled(H, seed=k)
        assert sorted(d for _, d in R.degree()) == sorted(deg.tolist())  # degrees kept
        rc = nx.community.louvain_communities(R, weight=None, seed=k)
        null_q.append(nx.community.modularity(R, rc, weight=None))
        null_k.append(len(rc))
        rorder = sorted(R.nodes())
        rlab, rres = infomap(R, k + 1, rorder, {n: i for i, n in enumerate(rorder)})
        null_savings.append(float(rres.relative_codelength_savings))
        null_giant.append(collections.Counter(rlab).most_common(1)[0][1])
    z = (np.mean(L_q) - np.mean(null_q)) / np.std(null_q, ddof=1)
    # louvain-steps.js only says its 0.228 comes from "configuration-model shuffles".
    # Our GUESS at that recipe (the course's code is not public): a networkx
    # configuration-model draw with self-loops and parallel links dropped, which loses
    # some links. Run it too, to see whether it explains the gap.
    cm_q, cm_lost = [], []
    for k in range(N_SHUFFLES):
        C = nx.Graph(nx.configuration_model(deg.tolist(), seed=k))  # Graph() merges parallels
        C.remove_edges_from(list(nx.selfloop_edges(C)))
        cm_lost.append(m - C.number_of_edges())
        cm_q.append(nx.community.modularity(
            C, nx.community.louvain_communities(C, weight=None, seed=k), weight=None))
    print("null Q", fmt(np.mean(null_q)), "+-", fmt(np.std(null_q, ddof=1)), "z", round(z))

    # ---------------------------------------------------------- metadata sanity
    meta = nodes.set_index("node_id").loc[order]
    era = meta.era.to_numpy()
    sub = meta.subfields.fillna("none").to_numpy()  # empty = "none", as in exercise 4.5
    era_L = [nmi(lab, era) for lab in L]
    era_I = [nmi(lab, era) for lab in I]
    sub_L = [nmi(lab, sub) for lab in L]
    sub_I = [nmi(lab, sub) for lab in I]

    # ---------------------------------------------------------- course claims
    meta_names = nodes.set_index("node_id").loc[order, "name"].to_numpy()

    def together(a, b):
        return sum(lab[idx[a]] == lab[idx[b]] for lab in L)
    claims = {
        ("René_Descartes", "John_Locke"): 8,
        ("Avicenna", "Galileo_Galilei"): 3,
        ("Aristotle", "Thomas_Aquinas"): 1,
    }
    for (a, b), course in claims.items():
        got = together(a, b)
        check(f"{a.replace('_', ' ')} and {b.replace('_', ' ')} share a department",
              f"{got} of 10 Louvain runs", f"{course} of 10 (week 4 page)", got == course,
              "Counted directly: same label in the same run, no matching step.")
    # which runs put Avicenna with Galileo, and who leads (highest degree) that group?
    ag = []
    for seed, lab in zip(LOUVAIN_SEEDS, L):
        if lab[idx["Avicenna"]] == lab[idx["Galileo_Galilei"]]:
            group = np.where(lab == lab[idx["Avicenna"]])[0]
            ag.append((seed, meta_names[group[np.argmax(deg[group])]]))
    q_lo, q_hi = min(L_q), max(L_q)
    check("Louvain on 10 seeds: Q range, number of departments",
          f"Q {fmt(q_lo)}–{fmt(q_hi)}, {min(L_k)}–{max(L_k)} departments",
          "Q 0.500–0.508, 8, 9 or 10 (week 4 page)",
          round(q_lo, 3) >= 0.500 and round(q_hi, 3) <= 0.508 and set(L_k) <= {8, 9, 10},
          "networkx 3.7, seeds 0–9.")
    check("NMI between Louvain runs: all 45 pairs; seeds 0 vs 1",
          f"{fmt(min(LL), 2)}–{fmt(max(LL), 2)}; {fmt(nmi(L[0], L[1]), 2)}",
          "0.65–0.83; 0.76 (week 4 page)",
          (fmt(min(LL), 2), fmt(max(LL), 2), fmt(nmi(L[0], L[1]), 2)) == ("0.65", "0.83", "0.76"),
          "sklearn normalized_mutual_info_score.")
    check("NMI between the Louvain partition and the century lists",
          f"{fmt(min(era_L), 2)}–{fmt(max(era_L), 2)} over 10 runs", "0.40 (week 4 page)",
          min(era_L) <= 0.40 <= max(era_L), "Same function, era column as labels.")
    check("Degree-preserving null: Louvain Q on shuffled networks",
          f"{fmt(np.mean(null_q))} ± {fmt(np.std(null_q, ddof=1))} ({N_SHUFFLES} shuffles)",
          "0.228 ± 0.002 (week 4 page)",
          abs(np.mean(null_q) - 0.228) <= 0.002,
          f"nx.double_edge_swap, {SWAPS_PER_EDGE} swaps per link; degrees asserted equal.")
    check("Our guess at the course's null: configuration model, self-loops and parallel links dropped",
          f"{fmt(np.mean(cm_q))} ± {fmt(np.std(cm_q, ddof=1))}, losing {min(cm_lost)}–{max(cm_lost)} links per draw",
          "0.228 ± 0.002 (week 4 page)", abs(np.mean(cm_q) - 0.228) <= 0.002,
          "Likely explains the difference above (dropping links makes the null sparser); "
          "a guess, since the course's code is not public.")
    check("Modularity: networkx vs the per-community formula, by hand",
          f"max difference {q_diff:.1e} over 10 runs", "should be 0", q_diff < 1e-12,
          "Q = Σ_c [l_c/m − (d_c/2m)²] written out in plain Python.")
    check("NMI: sklearn vs 2I/(H1+H2), by hand",
          f"max difference {nmi_diff:.1e} over {len(allpairs)} pairs", "should be 0",
          nmi_diff < 1e-12, "Formula from the week page, plain Python logs.")
    check("Infomap codelength vs the map equation, by hand",
          f"max difference {cl_diff:.1e} bits over 10 runs", "should be 0", cl_diff < 1e-9,
          "Two-level map equation with p = k/2m written out ourselves.")
    check("Every Louvain department is connected (the Leiden worry)",
          f"{disconnected} disconnected departments in 10 runs", "0", disconnected == 0,
          "nx.is_connected on each department's subgraph.")

    # ---------------------------------------------------------- reading check: the Poles
    # One tradition we can label without either algorithm: Wikipedia's own lead
    # sentence. Who does the node file describe as "Polish", and where do they sit?
    polish = np.array(["Polish" in str(t) for t in meta.description])
    pol_L = collections.Counter(ref[polish])
    pol_I = collections.Counter(iref[polish])
    out["polish"] = {"n": int(polish.sum()),
                     "louvain": {dept_names[k]: v for k, v in pol_L.most_common()},
                     "infomap": {team_names.get(k, f"team {k}"): v for k, v in pol_I.most_common()}}
    print("Polish leads:", out["polish"])

    # ---------------------------------------------------------- per-philosopher data
    def neighbours_by_dept(n):
        c = collections.Counter(ref[idx[v]] for v in H[n])
        return [int(c.get(d, 0)) for d in range(len(dept_names))]

    def blurb(text, limit=170):
        text = str(text)
        return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"

    people = []
    for i, n in enumerate(order):
        people.append({
            "id": n, "name": meta.name.iloc[i], "url": meta.url.iloc[i],
            "era": era[i], "sub": "" if sub[i] == "none" else sub[i],
            "blurb": blurb(meta.description.iloc[i]), "deg": int(deg[i]),
            "dept": int(ref[i]), "team": int(iref[i]),
            "stayL": int(stay_L[i]), "stayI": int(stay_I[i]),
            "links": neighbours_by_dept(n),
        })

    def top(mask, k):
        ii = np.where(mask)[0]
        return [meta.name.iloc[j] for j in ii[np.argsort(-deg[ii], kind="stable")][:k]]

    depts = []
    for d in range(len(dept_names)):
        mask = ref == d
        depts.append({
            "id": d, "name": dept_names[d], "size": int(mask.sum()),
            "short": dept_short[d],
            "top": top(mask, 8),
            "eras": collections.Counter(era[mask]).most_common(3),
            "secure_share": float((security[mask] == n_runs).mean()),
        })
    teams = []
    for t in np.unique(iref):
        mask = iref == t
        split = collections.Counter(ref[mask])
        teams.append({
            "id": int(t), "name": team_names.get(t, ""), "size": int(mask.sum()),
            "top": top(mask, 6),
            "home": -1 if team_home[t] is None else int(team_home[t]),  # -1: tied, no home
            "purity": max(split.values()) / mask.sum(),
            "split": {int(k): int(v) for k, v in split.most_common()},
        })

    # award material: contested big names and never-moved hubs
    big = deg >= 40
    contested = sorted(np.where(big)[0], key=lambda i: (security[i], -deg[i]))[:6]
    steady = sorted(np.where(security == n_runs)[0], key=lambda i: -deg[i])[:6]
    hot_desk = sorted(np.where(deg >= 20)[0], key=lambda i: (security[i], -deg[i]))[:6]

    def card(i):
        return {"name": meta.name.iloc[i], "id": order[i], "deg": int(deg[i]),
                "security": int(security[i]), "stayL": int(stay_L[i]),
                "stayI": int(stay_I[i]), "dept": dept_names[ref[i]],
                "team": team_names.get(iref[i], ""),
                "links": {dept_names[d]: c for d, c in
                          enumerate(neighbours_by_dept(order[i])) if c}}

    aristotle = idx["Aristotle"]
    ari_with, ari_runs = [], []
    for seed, lab in zip(LOUVAIN_SEEDS, L):  # where is Aristotle when he is not with Plato?
        mates = np.where(lab == lab[aristotle])[0]
        ari_with.append("Plato" in [order[j] for j in mates])
        best = [meta.name.iloc[j] for j in mates[np.argsort(-deg[mates], kind="stable")]
                if j != aristotle][:3]
        ari_runs.append({"seed": seed, "size": len(mates), "with": best})

    out.update({
        "settings": {
            "network": "undirected giant component, unweighted (weight=None)",
            "louvain": f"networkx {nx.__version__} louvain_communities, resolution={LOUVAIN_RESOLUTION}, seeds {LOUVAIN_SEEDS[0]}–{LOUVAIN_SEEDS[-1]}",
            "infomap": f"infomap two-level, undirected, unweighted, num_trials={INFOMAP_TRIALS}, seeds {INFOMAP_SEEDS[0]}–{INFOMAP_SEEDS[-1]}",
        },
        "n": len(order), "m": m,
        "louvain": {"q": L_q, "k": L_k, "ref_seed": LOUVAIN_SEEDS[l_ref],
                    "mean_nmi": l_mean.tolist()},
        "infomap": {"k": I_k, "q": I_q, "codelength": [r.codelength for r in I_res],
                    "one_level": I_res[0].one_level_codelength, "savings": I_savings,
                    "ref_seed": INFOMAP_SEEDS[i_ref], "mean_nmi": i_mean.tolist()},
        "nmi": {"LL": LL, "II": II, "LI": LI, "II10": II10, "LI10": LI10,
                "ref_pair": nmi(ref, iref), "ceiling": nmi_ceiling},
        "null": {"cm_q": cm_q, "cm_lost": cm_lost, "q": null_q, "k": null_k, "savings": null_savings, "giant": null_giant,
                 "z": float(z)},
        "meta_nmi": {"era_L": era_L, "era_I": era_I, "sub_L": sub_L, "sub_I": sub_I},
        "security": {"n_runs": n_runs,
                     "hist": collections.Counter(security.tolist()).most_common(),
                     "all": int((security == n_runs).sum()),
                     "most": int((security >= n_runs - 1).sum()),
                     "coin": int((security <= n_runs // 2).sum()),
                     "nested": int(nested.sum())},
        "depts": depts, "teams": teams, "people": people,
        "awards": {"contested": [card(i) for i in contested],
                   "steady": [card(i) for i in steady],
                   "hot_desk": [card(i) for i in hot_desk],
                   "aristotle": card(aristotle),
                   "aristotle_with_plato": int(sum(ari_with)),
                   "aristotle_runs": ari_runs},
    })

    # ---------------------------------------------------------- display strings
    pct = lambda a, b: f"{100 * a / b:.0f}%"
    s = out["security"]
    out["fmt"] = {
        "n": f"{len(order):,}", "m": f"{m:,}",
        "L_q_range": f"{fmt(q_lo)}–{fmt(q_hi)}",
        "L_k_range": f"{min(L_k)}–{max(L_k)}",
        "L_ref_seed": str(LOUVAIN_SEEDS[l_ref]),
        "L_ref_q": fmt(L_q[l_ref]), "L_ref_k": str(L_k[l_ref]),
        "I_k_range": f"{min(I_k)}–{max(I_k)}",
        "I_ref_seed": str(INFOMAP_SEEDS[i_ref]), "I_ref_k": str(I_k[i_ref]),
        "I_q_range": f"{fmt(min(I_q))}–{fmt(max(I_q))}",
        "I_cl_range": f"{fmt(min(r.codelength for r in I_res))}–{fmt(max(r.codelength for r in I_res))}",
        "I_one_level": fmt(I_res[0].one_level_codelength),
        "I_savings_range": f"{100 * min(I_savings):.1f}–{100 * max(I_savings):.1f}%",
        "LL_range": f"{fmt(min(LL), 2)}–{fmt(max(LL), 2)}", "LL_mean": fmt(np.mean(LL), 2),
        "II_range": f"{fmt(min(II), 2)}–{fmt(max(II), 2)}", "II_mean": fmt(np.mean(II), 2),
        "LI_range": f"{fmt(min(LI), 2)}–{fmt(max(LI), 2)}", "LI_mean": fmt(np.mean(LI), 2),
        "II10_range": f"{fmt(min(II10), 2)}–{fmt(max(II10), 2)}", "II10_mean": fmt(np.mean(II10), 2),
        "LI10_range": f"{fmt(min(LI10), 2)}–{fmt(max(LI10), 2)}", "LI10_mean": fmt(np.mean(LI10), 2),
        "sec_all_10": f"{sec_all_10:,}",
        "ref_pair_nmi": fmt(nmi(ref, iref), 2), "nmi_ceiling": fmt(nmi_ceiling, 2),
        "null_q": f"{fmt(np.mean(null_q))} ± {fmt(np.std(null_q, ddof=1))}",
        "null_k_range": f"{min(null_k)}–{max(null_k)}",
        "cm_q": f"{fmt(np.mean(cm_q))} ± {fmt(np.std(cm_q, ddof=1))}",
        "cm_lost": f"{min(cm_lost)}–{max(cm_lost)}",
        "null_z": f"{z:.0f}",
        "null_savings_max": f"{100 * max(null_savings):.1f}%",
        "null_giant_min": f"{min(null_giant):,}",
        "n_shuffles": str(N_SHUFFLES), "swaps": str(SWAPS_PER_EDGE),
        "era_L": f"{fmt(min(era_L), 2)}–{fmt(max(era_L), 2)}",
        "era_I": f"{fmt(min(era_I), 2)}–{fmt(max(era_I), 2)}",
        "sub_L": f"{fmt(min(sub_L), 2)}–{fmt(max(sub_L), 2)}",
        "sub_I": f"{fmt(min(sub_I), 2)}–{fmt(max(sub_I), 2)}",
        "n_runs": str(n_runs),
        "sec_all": f"{s['all']:,}", "sec_all_pct": pct(s["all"], len(order)),
        "sec_most": f"{s['most']:,}", "sec_most_pct": pct(s["most"], len(order)),
        "sec_coin": f"{s['coin']:,}", "sec_coin_pct": pct(s["coin"], len(order)),
        "coin_cut": str(n_runs // 2),
        "most_cut": str(n_runs - 1),
        "in_share_secure": f"{100 * np.median(in_share[security == n_runs]):.0f}%",
        "in_share_coin": f"{100 * np.median(in_share[security <= n_runs // 2]):.0f}%",
        "ag_seeds": ", ".join(str(x[0]) for x in ag),
        "ag_leaders": "; ".join(f"seed {x[0]}: {x[1]}" for x in ag),
        "sub_none_pct": pct(int((sub == "none").sum()), len(order)),
        "nested": f"{s['nested']:,}", "nested_pct": pct(s["nested"], len(order)),
        "n_teams_ref": str(len(teams)),
        "ari_with_plato": str(sum(ari_with)),
        "nx_version": nx.__version__,
        "pol_n": str(int(polish.sum())),
        "pol_L_k": str(len(pol_L)), "pol_I_k": str(len(pol_I)),
        "pol_I_top": str(pol_I.most_common(1)[0][1]),
        "pol_L_top": str(pol_L.most_common(1)[0][1]),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":"),
                              default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    print(f"wrote {OUT.relative_to(REPO)} ({OUT.stat().st_size / 1024:.0f} kB)")
    for d in depts:
        print(f"  dept {d['id']} {d['name']:32s} {d['size']:4d}  {', '.join(d['top'][:6])}")
    for t in sorted(teams, key=lambda t: -t["size"]):
        if t["size"] >= 8:
            print(f"  team {t['id']:2d} {t['name'] or '-':34s} {t['size']:4d} home {t['home']} purity {t['purity']:.2f} {', '.join(t['top'])}")
            if t["purity"] < 0.8:
                for d, c in t["split"].items():
                    who = [p["name"] for p in sorted(people, key=lambda p: -p["deg"])
                           if p["team"] == t["id"] and p["dept"] == d][:6]
                    print(f"        {c:3d} from dept {d}: {', '.join(who)}")
    print("aristotle", ari_runs)
    for key in ("contested", "steady", "hot_desk"):
        for c in out["awards"][key]:
            print(f"  {key:9s} {c['name']:28s} deg {c['deg']:3d} security {c['security']:2d} (L {c['stayL']}/9, I {c['stayI']}/10) {c['dept']} | {c['links']}")
    print({k: v for k, v in out["fmt"].items()})


if __name__ == "__main__":
    main()
