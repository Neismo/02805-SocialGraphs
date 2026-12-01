# /// script
# requires-python = ">=3.12"
# dependencies = ["networkx==3.7", "pandas>=2.2", "numpy>=2.0", "scipy>=1.14"]
# ///
"""
Week 2 go-nuts: "How we checked" for the Null Model Casino.

Every headline number in docs/week2/data/casino.json is re-derived here a second,
independent way, and the null itself is audited:

  1. Real values again, WITHOUT networkx: plain Python on the raw TSV lines and numpy /
     scipy matrix algebra (A^3 for triangles, csgraph BFS for distances, ...).
  2. Hand-countable facts straight from the TSV text: Spider-Man's degree, the 17
     isolates, the nine-character island and the fact that no link leaves it.
  3. Reproducibility: shuffles 0-19 of all three decks are regenerated from their seeds
     and re-measured with the numpy versions; they must equal the stored null values.
  4. A second road to the same null: the configuration model (stubs paired at random)
     for the undirected deck, and networkx's own 3-edge directed swap, the directed
     configuration model and a pen-and-paper expectation for reciprocity. networkx's swap
     deals more reciprocity than ours; three side runs test why (the island stays sealed).
  5. Did we shuffle enough? 200 decks at 20 x m swaps instead of 10 x m.
  6. The course page's own numbers (week 2, Parts 4, 7 and 8) against ours, including a
     giant-component-only ensemble, which is what the course's explorable runs on.
  7. Optional, if the week-5 text zip is given: do the nine island pages mention Morituri?

Usage:  uv run scripts/week2/check_casino.py [path/to/marvel_pages.zip]
Reads:  docs/week2/data/casino.json   Writes: docs/week2/data/checks.json
"""

import json
import sys
import urllib.parse
import zipfile
from pathlib import Path

import networkx as nx
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, shortest_path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import null_casino as nc  # noqa: E402  (same loader, same shuffles, same seeds)

ROOT = nc.ROOT
CASINO = ROOT / "docs" / "week2" / "data" / "casino.json"
OUT = ROOT / "docs" / "week2" / "data" / "checks.json"
N_SIDE = 200          # size of each side ensemble below (configuration model, 20 x m, ...)
SIDE_SEED = 7_000     # side ensembles use seeds SIDE_SEED + i (disjoint from the main ones)
N_REPRO = 20          # shuffles regenerated from their seeds in check 3


# ------------------------------------------------------------ 1. numpy / plain-python measures
def raw_edges():
    """The edge list read as plain text, no pandas, no networkx."""
    out = []
    for line in (nc.DATA / "week1_edges.tsv").read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        a, b = line.split("\t")
        out.append((a, b))
    return out


def raw_nodes():
    lines = (nc.DATA / "week1_nodes.tsv").read_text(encoding="utf-8").splitlines()
    rows = [l.split("\t")[0] for l in lines if l and not l.startswith("#")]
    return rows[1:]  # drop the header row


def adjacency(nodes, links):
    """Symmetric 0/1 adjacency matrix of an undirected simple graph."""
    idx = {v: i for i, v in enumerate(nodes)}
    A = np.zeros((len(nodes), len(nodes)), dtype=np.int64)
    for a, b in links:
        A[idx[a], idx[b]] = A[idx[b], idx[a]] = 1
    return A


def np_measures(A):
    """The seven undirected properties from the adjacency matrix alone."""
    k = A.sum(1)
    m = int(A.sum() // 2)
    tri_i = np.diag(A @ A @ A) / 2                     # links among i's neighbours = e_i
    with np.errstate(divide="ignore", invalid="ignore"):
        Ci = np.where(k >= 2, 2 * tri_i / (k * (k - 1)), 0.0)
    ncomp, lab = connected_components(csr_matrix(A), directed=False)
    sizes = np.bincount(lab)
    g = np.flatnonzero(lab == sizes.argmax())          # largest component
    d = shortest_path(csr_matrix(A[np.ix_(g, g)]), unweighted=True, directed=False)
    mean_d = d[np.triu_indices(len(g), 1)].mean()
    linked = k > 0
    knn = (A @ k)[linked] / k[linked]                  # mean neighbour degree per node
    i, j = np.nonzero(A)                               # every link, both orientations
    r = np.corrcoef(k[i], k[j])[0, 1]                  # Newman's r = Pearson over link ends
    return {
        "clustering": float(Ci.mean()),
        "distance": float(mean_d),
        "stranded": int(np.sum(linked & (lab != sizes.argmax()))),
        "isolates": int(np.sum(~linked)),
        "hub_share": float(k.max() / m),
        "friend_degree": float(knn.mean()),
        "assortativity": float(r),
        "_triangles": int(round(np.trace(A @ A @ A) / 6)),
        "_friend_at_least_as_big": float(np.mean([
            np.mean(k[np.flatnonzero(A[v])] >= k[v]) for v in np.flatnonzero(linked)])),
    }


def py_reciprocity(arcs):
    s = set(arcs)
    return sum((b, a) in s for a, b in arcs) / len(arcs)


# ------------------------------------------------------------ helpers
def summary(xs):
    xs = np.asarray(xs, dtype=float)
    return {"mean": float(xs.mean()), "sd": float(xs.std(ddof=1)), "n": len(xs)}


def simple_from_multigraph(M):
    """Collapse a configuration-model multigraph: drop parallel links and self-loops."""
    H = nx.DiGraph(M) if M.is_directed() else nx.Graph(M)
    H.remove_edges_from(list(nx.selfloop_edges(H)))
    return H


def main():
    casino = json.loads(CASINO.read_text())
    P = {p["id"]: p for p in casino["properties"]}
    checks = {"n_side": N_SIDE, "n_repro": N_REPRO}

    D, names = nc.load_marvel()
    U = D.to_undirected()
    nodes = list(D.nodes())

    # ---- 1. real values, independently
    arcs = raw_edges()
    links = {frozenset(e) for e in arcs}
    A = adjacency(nodes, [tuple(l) for l in links])
    npm = np_measures(A)
    indep = {"reciprocity": py_reciprocity(arcs), **{k: v for k, v in npm.items() if not k.startswith("_")}}
    checks["real_values"] = [
        {"id": pid, "networkx": P[pid]["real"], "independent": indep[pid],
         "abs_diff": abs(P[pid]["real"] - indep[pid])} for pid in P]
    checks["triangles"] = {"numpy_trace": npm["_triangles"],
                           "networkx": sum(nx.triangles(U).values()) // 3}
    checks["transitivity"] = nx.transitivity(U)

    # ---- 2. hand counts from the raw TSV text
    nbrs = {}
    for a, b in arcs:
        nbrs.setdefault(a, set()).add(b)
        nbrs.setdefault(b, set()).add(a)
    hub_id = max(nbrs, key=lambda v: len(nbrs[v]))
    island = set(casino["network"]["island_ids"])
    touching = [(a, b) for a, b in arcs if a in island or b in island]
    checks["hand_counts"] = {
        "edge_rows": len(arcs), "node_rows": len(raw_nodes()),
        "distinct_undirected_links": len(links),
        "hub": hub_id, "hub_distinct_neighbours": len(nbrs[hub_id]),
        "isolates_in_no_edge_row": len(set(raw_nodes()) - set(nbrs)),
        "island_rows_touching": len(touching),
        "island_rows_leaving": sum(not (a in island and b in island) for a, b in touching),
    }

    # ---- 3. reproduce stored null values from the seeds, measured the numpy way
    worst = {pid: 0.0 for pid in P}
    giant = U.subgraph(max(nx.connected_components(U), key=len)).copy()
    for i in range(N_REPRO):
        Hu = nc.shuffle_undirected(U, seed=nc.SEED + i)
        Hd = nc.shuffle_directed(D, seed=nc.SEED + nc.DIRECTED_SEED_OFFSET + i)
        Hg = nc.shuffle_undirected(giant, seed=nc.SEED + nc.GIANT_SEED_OFFSET + i)
        m2 = np_measures(adjacency(nodes, list(Hu.edges())))
        m2["reciprocity"] = py_reciprocity(list(Hd.edges()))
        m2["distance"] = np_measures(adjacency(nodes, list(Hg.edges())))["distance"]  # giant deck
        for pid in P:  # casino.json stores null values rounded to 6 decimals
            worst[pid] = max(worst[pid], abs(round(m2[pid], 6) - P[pid]["null"][i]))
    checks["reproduce_from_seeds"] = {"shuffles": N_REPRO, "stored_decimals": 6, "max_abs_diff": worst}

    # ---- 4. second road: configuration model (and a different directed swap)
    seq = [d for _, d in U.degree()]
    cm_C, cm_lost, cm_lost_hub = [], [], []
    hub_set = {v for v, _ in sorted(U.degree(), key=lambda x: -x[1])[:10]}  # 10 biggest hubs
    for i in range(N_SIDE):
        M = nx.configuration_model(seq, seed=SIDE_SEED + i)
        M = nx.relabel_nodes(M, dict(enumerate(U.nodes())))
        H = simple_from_multigraph(M)
        lost = M.number_of_edges() - H.number_of_edges()
        cm_lost.append(lost)
        # lost stubs per node = real degree - simple degree; share of them on the 10 hubs
        deficit = {v: U.degree(v) - H.degree(v) for v in U}
        cm_lost_hub.append(sum(deficit[v] for v in hub_set) / max(1, sum(deficit.values())))
        cm_C.append(nx.average_clustering(H))
    dcm_r, dcm_lost, d3_r = [], [], []
    d3_leaving, sep_r, d3_from_ours_r = [], [], []
    kin = [D.in_degree(v) for v in D]
    kout = [D.out_degree(v) for v in D]
    rest = [v for v in D if v not in island]
    for i in range(N_SIDE):
        M = nx.directed_configuration_model(kin, kout, seed=SIDE_SEED + i)
        H = simple_from_multigraph(M)
        dcm_lost.append(M.number_of_edges() - H.number_of_edges())
        dcm_r.append(nx.overall_reciprocity(H))
        H3 = D.copy()
        nx.directed_edge_swap(H3, nswap=nc.SWAPS_PER_LINK * D.number_of_edges(),
                              max_tries=1000 * D.number_of_edges(), seed=SIDE_SEED + i)
        assert dict(H3.in_degree()) == dict(D.in_degree())
        assert dict(H3.out_degree()) == dict(D.out_degree())
        d3_r.append(nx.overall_reciprocity(H3))
        # Why networkx deals more reciprocity: its move rewires a path u->v->x->y into
        # u->x->v->y, so all four characters sit in one connected piece and no link can
        # ever move between the nine-character island and the rest. Three tests:
        # (a) count links between island and rest in networkx's decks (expect 0);
        d3_leaving.append(sum((a in island) != (b in island) for a, b in H3.edges()))
        # (b) our swap run on the island and on the rest SEPARATELY (expect networkx's value);
        Hi = nc.shuffle_directed(D.subgraph(island), seed=SIDE_SEED + 20_000 + i)
        Hr = nc.shuffle_directed(D.subgraph(rest), seed=SIDE_SEED + 30_000 + i)
        sep_r.append(nx.overall_reciprocity(nx.compose(Hi, Hr)))
        # (c) networkx's swap started from one of our decks, island already opened (expect ours).
        H4 = nc.shuffle_directed(D, seed=SIDE_SEED + 40_000 + i)
        nx.directed_edge_swap(H4, nswap=nc.SWAPS_PER_LINK * D.number_of_edges(),
                              max_tries=1000 * D.number_of_edges(), seed=SIDE_SEED + i)
        d3_from_ours_r.append(nx.overall_reciprocity(H4))
    # pen-and-paper expectation: in a random directed network with these degrees, a link
    # i->j exists with probability ~ p_ij = out_i * in_j / m (capped at 1). A pair is
    # reciprocated with probability ~ p_ij * p_ji, so reciprocity ~ sum_{i != j} p_ij p_ji / m.
    m_d = D.number_of_edges()
    p_ij = np.minimum(np.outer(kout, kin) / m_d, 1.0)
    np.fill_diagonal(p_ij, 0.0)
    analytic_r = float((p_ij * p_ij.T).sum() / m_d)
    checks["second_road"] = {
        "analytic_reciprocity": analytic_r,
        "config_clustering": summary(cm_C), "config_links_lost": summary(cm_lost),
        "config_lost_on_top10_hubs": summary(cm_lost_hub),
        "swap_clustering": {"mean": P["clustering"]["null_mean"], "sd": P["clustering"]["null_sd"]},
        "directed_config_reciprocity": summary(dcm_r), "directed_config_links_lost": summary(dcm_lost),
        "nx_3edge_swap_reciprocity": summary(d3_r),
        "nx_3edge_swap_links_island_to_rest_max": max(d3_leaving),
        "swap_island_and_rest_separately_reciprocity": summary(sep_r),
        "nx_3edge_swap_from_our_deck_reciprocity": summary(d3_from_ours_r),
        "swap_reciprocity": {"mean": P["reciprocity"]["null_mean"], "sd": P["reciprocity"]["null_sd"]},
    }

    # ---- 5. enough swaps? 20 x m instead of 10 x m
    c20, r20, a20, kept20 = [], [], [], []
    links_u = {frozenset(e) for e in U.edges()}
    for i in range(N_SIDE):
        Hu = nc.shuffle_undirected(U, seed=SIDE_SEED + 50_000 + i, swaps_per_link=20)
        Hd = nc.shuffle_directed(D, seed=SIDE_SEED + 60_000 + i, swaps_per_link=20)
        assert dict(Hu.degree()) == dict(U.degree())
        c20.append(nx.average_clustering(Hu))
        a20.append(nx.degree_assortativity_coefficient(Hu))
        r20.append(nx.overall_reciprocity(Hd))
        kept20.append(len(links_u & {frozenset(e) for e in Hu.edges()}) / len(links_u))
    checks["twenty_x_m"] = {
        "clustering": summary(c20), "reciprocity": summary(r20), "assortativity": summary(a20),
        "kept_undirected": summary(kept20),
        "kept_undirected_10x": casino["deck_checks"]["kept_undirected_mean"],
    }

    # ---- 6. the course page's numbers. GCC-only ensemble = what the explorable runs on.
    G = U.subgraph(max(nx.connected_components(U), key=len)).copy()
    gC = [nx.average_clustering(nc.shuffle_undirected(G, seed=SIDE_SEED + 90_000 + i))
          for i in range(N_SIDE)]
    real_gC = nx.average_clustering(G)
    s = summary(gC)
    checks["course"] = [
        {"what": "undirected links", "course": "1,434", "ours": U.number_of_edges()},
        {"what": "reciprocity", "course": "39%", "ours": P["reciprocity"]["real"]},
        {"what": "average clustering, whole network", "course": "0.31", "ours": P["clustering"]["real"]},
        {"what": "transitivity", "course": "0.18", "ours": checks["transitivity"]},
        {"what": "mean distance, giant component", "course": "2.7", "ours": P["distance"]["real"]},
        {"what": "Spider-Man's degree", "course": "106", "ours": casino["network"]["hub_degree"]},
        {"what": "clustering, giant component (277 nodes)", "course": "0.32", "ours": real_gC},
        {"what": "shuffled clustering, giant component", "course": "0.155 ± 0.009",
         "ours": f"{s['mean']:.3f} ± {s['sd']:.3f}"},
        {"what": "z-score of real clustering, giant component", "course": "eighteen",
         "ours": (real_gC - s["mean"]) / s["sd"]},
        {"what": "mean degree of a random character", "course": "about 10",
         "ours": casino["network"]["mean_degree_linked"]},
        {"what": "mean degree of a random friend", "course": "about 25", "ours": P["friend_degree"]["real"]},
        {"what": "friend at least as connected", "course": "three out of four",
         "ours": npm["_friend_at_least_as_big"]},
        # the Erdos-Renyi table (casino.json) against the page's random-network numbers
        {"what": "ER table: clustering", "course": "0.03", "ours": P["clustering"]["er_mean"]},
        {"what": "ER table: mean distance", "course": "2.8", "ours": P["distance"]["er_mean"]},
        {"what": "ER table: biggest hub's degree", "course": "about 19",
         "ours": P["hub_share"]["er_mean"] * U.number_of_edges()},
        {"what": "ER table: isolated characters", "course": "0.02", "ours": P["isolates"]["er_mean"]},
    ]

    # ---- 7. optional: what does the text say about the nine-character island?
    if len(sys.argv) > 1:
        with zipfile.ZipFile(sys.argv[1]) as z:
            pages = {urllib.parse.unquote(n.split("/")[-1][:-4]): z.read(n).decode("utf-8")
                     for n in z.namelist() if n.endswith(".txt") and "README" not in n}
        checks["island_text"] = {
            "island_pages_mentioning_morituri": sum("Morituri" in pages[v] for v in island),
            "island_pages": len(island),
            "other_pages_mentioning_morituri": sorted(
                names[v] for v in pages if v not in island and "Morituri" in pages[v]),
        }

    OUT.write_text(json.dumps(checks, indent=1, default=float))
    print(json.dumps(checks, indent=1, default=float))


if __name__ == "__main__":
    main()
