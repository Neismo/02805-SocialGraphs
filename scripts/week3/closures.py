# /// script
# requires-python = ">=3.12"
# dependencies = ["networkx==3.5", "pandas==2.3.3", "numpy==2.3.4", "scipy==1.16.3"]
# ///
"""Week 3, part 2: close stations one by one until the Marvel metro falls apart.

Run:  uv run scripts/week3/closures.py        (about 3 minutes on 8 cores)
Out:  docs/week3/data/closures.json

Network: the two-way (undirected) giant component, 277 stations. See marvel.giant().
Damage:  the size of the largest connected piece after k closures, k = 0 .. 277.
"Split in half" = the first k at which that piece holds fewer than half of the
original 277 stations (< 138.5).

Closure orders ("lines"):
  fixed list   rank every station once on the intact network, close top-down
  re-ranked    after every closure, recompute the measure on what is left and close
               the new top station (greedy; it finds the next bridge once the hubs are gone)
Ties in a score are broken alphabetically by page title, so every run is identical.
Degree has many ties, so we also re-run both re-ranked attacks with random tie-breaks
(TIE_RUNS_*) to see how much the halving point depends on that convention.

Compared to what: the same re-ranked attacks on SHUFFLES degree-preserving shuffles of
the giant component (week 2's null: every station keeps its number of tracks, who
connects to whom is randomised).
"""
from concurrent.futures import ProcessPoolExecutor

import networkx as nx
import numpy as np

from marvel import giant, load, write

SHUFFLES = 100          # null ensemble; the halving point's spread is ~3 closures, so
                        # 100 runs pin its mean to about +-0.3
SWAPS_PER_EDGE = 10     # week 2's rule: ten times the number of links in swaps
RANDOM_ORDERS = 1000    # random closure orders; cheap, so many
DIVERGE = 10            # "the two re-ranked lines part" = first closure where their
                        # largest pieces differ by at least this many stations
SEED = 2026             # random orders: numpy seed. Shuffle i uses seed i.
PAGERANK_ALPHA = 0.85   # the course's convention: follow a link with prob. 0.85
TIE_RUNS_DEG = 200      # re-ranked degree with random tie-breaks (cheap, so many)
TIE_RUNS_BTW = 20       # re-ranked betweenness with random tie-breaks (slow; ties are rare)
OVERLAP = 50            # "how alike are the two re-ranked orders": shared stations in the first 50


def gcc_size(K):
    return max((len(c) for c in nx.connected_components(K)), default=0)


def attack(H, score, rerank, tie=None, stop_below=None):
    """Close stations by `score`; return (closing order, largest-piece size after k closures).

    tie: station -> tie-break key (default: the page title, i.e. alphabetical).
    stop_below: stop as soon as the largest piece is smaller than this (None = close all).
    """
    tie = tie or {n: n for n in H}
    K = H.copy()
    sizes = [gcc_size(K)]
    order = []
    if not rerank:
        s = score(K)
        fixed = sorted(K, key=lambda n: (-s[n], tie[n]))
    while K.number_of_nodes():
        if rerank:
            s = score(K)
            v = min(K, key=lambda n: (-s[n], tie[n]))
        else:
            v = fixed[len(order)]
        K.remove_node(v)
        order.append(v)
        sizes.append(gcc_size(K))
        if stop_below is not None and sizes[-1] < stop_below:
            break
    return order, sizes


def uf_curve(H, order):
    """Largest-piece curve by union-find, adding stations back in reverse closing order.

    Used for the 1,000 random orders (fast) and, in checks.py, as an independent
    re-computation of the networkx curves.
    """
    N = len(order)
    parent, size = {}, {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    curve = [0] * (N + 1)
    best = 0
    for j, v in enumerate(reversed(order), start=1):     # j stations open again
        parent[v], size[v] = v, 1
        best = max(best, 1)
        for w in H[v]:
            if w in parent:
                a, b = find(v), find(w)
                if a != b:
                    if size[a] < size[b]:
                        a, b = b, a
                    parent[b] = a
                    size[a] += size[b]
                    best = max(best, size[a])
        curve[N - j] = best
    return curve


def halving(sizes, N):
    return next(k for k, s in enumerate(sizes) if s < N / 2)


def robustness(sizes, N):
    """Schneider et al.'s R: mean share of stations still in the largest piece, over
    the whole closing sequence. A threshold-free summary of a whole curve."""
    return sum(sizes[1:]) / N / N


DEG = lambda K: dict(K.degree())
BTW = nx.betweenness_centrality


def BTW_ROUNDED(K):
    # rounded so that equal betweenness computed in a different summation order still ties
    return {n: round(b, 9) for n, b in nx.betweenness_centrality(K).items()}


def tie_run(args):
    """One re-ranked attack on the real network with random tie-breaks; returns the halving point."""
    kind, seed = args
    H = giant(load()[0])
    rng = np.random.default_rng(seed)
    tie = dict(zip(sorted(H), rng.permutation(len(H)).tolist()))
    score = DEG if kind == "deg" else BTW_ROUNDED
    _, sizes = attack(H, score, rerank=True, tie=tie, stop_below=len(H) / 2)
    return halving(sizes, len(H))


def null_run(seed):
    H = giant(load()[0])
    R = H.copy()
    m = R.number_of_edges()
    nx.double_edge_swap(R, nswap=SWAPS_PER_EDGE * m, max_tries=1000 * m, seed=seed)
    assert sorted(dict(R.degree()).values()) == sorted(dict(H.degree()).values())
    _, deg = attack(R, DEG, rerank=True)
    _, btw = attack(R, BTW, rerank=True)
    return dict(seed=seed, connected=nx.is_connected(R), deg=deg, btw=btw,
                triangles=sum(nx.triangles(R).values()) // 3)


def main():
    G, names = load()
    H = giant(G)
    N = H.number_of_nodes()

    pr = nx.pagerank(G, alpha=PAGERANK_ALPHA)        # directed: PageRank is about arrows
    lines = {
        "degree_fixed":       (DEG, False),
        "betweenness_fixed":  (BTW, False),
        "closeness_fixed":    (nx.closeness_centrality, False),
        "pagerank_fixed":     (lambda K: {n: pr[n] for n in K}, False),
        "degree_rerank":      (DEG, True),
        "betweenness_rerank": (BTW, True),
    }
    out = {}
    for name, (score, rerank) in lines.items():
        order, sizes = attack(H, score, rerank)
        out[name] = dict(order=order, sizes=sizes, half=halving(sizes, N),
                         R=robustness(sizes, N))
        print(f"{name:20s} split in half after {out[name]['half']:3d}   R = {out[name]['R']:.3f}")

    rng = np.random.default_rng(SEED)
    nodes = sorted(H)
    rand = np.array([uf_curve(H, list(rng.permutation(nodes))) for _ in range(RANDOM_ORDERS)])
    rand_half = [halving(c, N) for c in rand]
    print(f"random (x{RANDOM_ORDERS})        split in half after {np.mean(rand_half):.1f} "
          f"(5-95%: {np.percentile(rand_half, 5):.0f}-{np.percentile(rand_half, 95):.0f})")

    with ProcessPoolExecutor() as ex:
        null = list(ex.map(null_run, range(SHUFFLES)))
        # tie-break sensitivity: seeds SEED+1 .. so they do not reuse the random orders' stream
        tie_deg = np.array(list(ex.map(tie_run, [("deg", SEED + 1 + i) for i in range(TIE_RUNS_DEG)])))
        tie_btw = np.array(list(ex.map(tie_run, [("btw", SEED + 1001 + i) for i in range(TIE_RUNS_BTW)])))
    print(f"random tie-breaks: degree re-ranked {tie_deg.mean():.1f} ({tie_deg.min()}-{tie_deg.max()}) over "
          f"{TIE_RUNS_DEG}; betweenness re-ranked {tie_btw.min()}-{tie_btw.max()} over {TIE_RUNS_BTW}")
    nb = np.array([r["btw"] for r in null])
    nd = np.array([r["deg"] for r in null])
    nb_half = np.array([halving(c, N) for c in nb])
    nd_half = np.array([halving(c, N) for c in nd])
    nb_R = np.array([robustness(c, N) for c in nb])
    real_b = out["betweenness_rerank"]
    z_half = (real_b["half"] - nb_half.mean()) / nb_half.std(ddof=1)
    z_R = (real_b["R"] - nb_R.mean()) / nb_R.std(ddof=1)
    print(f"shuffles, betweenness re-ranked: {nb_half.mean():.1f} +- {nb_half.std(ddof=1):.1f} "
          f"(min {nb_half.min()}, max {nb_half.max()}); real {real_b['half']}; z = {z_half:.1f}")
    print(f"shuffles, degree re-ranked:      {nd_half.mean():.1f} +- {nd_half.std(ddof=1):.1f}; "
          f"real {out['degree_rerank']['half']}")
    print(f"R: real {real_b['R']:.3f}, shuffles {nb_R.mean():.3f} +- {nb_R.std(ddof=1):.3f}; z = {z_R:.1f}")
    print(f"shuffles connected: {sum(r['connected'] for r in null)}/{SHUFFLES}; "
          f"triangles real {sum(nx.triangles(H).values()) // 3}, "
          f"shuffled mean {np.mean([r['triangles'] for r in null]):.0f}")

    # the split itself: biggest single drops along the betweenness re-ranked line
    sizes, order = real_b["sizes"], real_b["order"]
    drops = sorted(((sizes[k - 1] - sizes[k] - 1, k, order[k - 1]) for k in range(1, N + 1)),
                   reverse=True)[:5]
    print("biggest cascades (stations cut off beyond the closed one):", drops)

    # what the network has broken into at the moment it splits in half
    K = H.copy()
    K.remove_nodes_from(order[:real_b["half"]])
    pieces = sorted(nx.connected_components(K), key=len, reverse=True)
    pieces = [sorted(p, key=lambda n: (-H.degree(n), n)) for p in pieces if len(p) >= 5]
    print("pieces at the split:", [(len(p), p[:6]) for p in pieces])
    # the two re-ranked lines close almost the same hubs first; where do they part?
    diverge = next(k for k in range(N + 1)
                   if abs(real_b["sizes"][k] - out["degree_rerank"]["sizes"][k]) >= DIVERGE)
    starts = [r["btw"][0] for r in null]
    # the degree-minus-betweenness gap, shuffle by shuffle (paired: same shuffle, both attacks)
    gap = nd_half - nb_half
    gap_real = out["degree_rerank"]["half"] - real_b["half"]
    print(f"gap per shuffle: {gap.mean():.1f} +- {gap.std(ddof=1):.1f} (min {gap.min()}, max {gap.max()}); "
          f"real {gap_real}; shuffles with gap >= real: {(gap >= gap_real).sum()}; betweenness no better: {(gap <= 0).sum()}")
    # how alike are the orders? common opening of all six, and overlap of the two re-ranked ones
    orders = [v["order"] for v in out.values()]
    common_open = next(k for k in range(N) if len({o[k] for o in orders}) > 1)
    rr = [out["betweenness_rerank"]["order"], out["degree_rerank"]["order"]]
    rerank_open = next(k for k in range(N) if rr[0][k] != rr[1][k])
    rerank_overlap = len(set(rr[0][:OVERLAP]) & set(rr[1][:OVERLAP]))
    print(f"all six orders open with the same {common_open}; re-ranked: same first {rerank_open}, "
          f"{rerank_overlap} shared in the first {OVERLAP}")

    band = lambda a: dict(mean=np.round(a.mean(0), 2).tolist(),
                          lo=np.percentile(a, 5, axis=0).tolist(),
                          hi=np.percentile(a, 95, axis=0).tolist())
    fewest_fixed = min(("degree_fixed", "betweenness_fixed", "closeness_fixed", "pagerank_fixed"),
                       key=lambda k: out[k]["half"])
    headline = {
        "half_btw_rerank": f"{real_b['half']}",
        "half_btw_rerank_pct": f"{100 * real_b['half'] / N:.0f}%",
        "half_deg_rerank": f"{out['degree_rerank']['half']}",
        "half_deg_fixed": f"{out['degree_fixed']['half']}",
        "half_btw_fixed": f"{out['betweenness_fixed']['half']}",
        "half_clo_fixed": f"{out['closeness_fixed']['half']}",
        "half_pr_fixed": f"{out['pagerank_fixed']['half']}",
        "half_fixed_best": f"{out[fewest_fixed]['half']}",
        "half_random": f"{np.mean(rand_half):.0f}",
        "half_random_lo": f"{np.percentile(rand_half, 5):.0f}",
        "half_random_hi": f"{np.percentile(rand_half, 95):.0f}",
        "null_btw_half": f"{nb_half.mean():.1f}", "null_btw_sd": f"{nb_half.std(ddof=1):.1f}",
        "null_btw_min": f"{nb_half.min()}", "null_btw_max": f"{nb_half.max()}",
        "null_deg_half": f"{nd_half.mean():.1f}", "null_deg_sd": f"{nd_half.std(ddof=1):.1f}",
        "null_btw_below_real": f"{int((nb_half <= real_b['half']).sum())}",
        # typographic minus sign (U+2212) for the page
        "z_half": f"{z_half:.1f}".replace("-", "\u2212"), "z_R": f"{z_R:.1f}".replace("-", "\u2212"),
        "R_real": f"{real_b['R']:.3f}", "R_null": f"{nb_R.mean():.3f}",
        "shuffles": f"{SHUFFLES}", "random_orders": f"{RANDOM_ORDERS:,}",
        "shuffles_connected": f"{sum(r['connected'] for r in null)}",
        "gap_real": f"{out['degree_rerank']['half'] - real_b['half']}",
        "gap_null": f"{gap.mean():.1f}", "gap_null_sd": f"{gap.std(ddof=1):.1f}",
        "gap_null_ge_real": f"{int((gap >= gap_real).sum())}",
        "gap_null_le0": f"{int((gap <= 0).sum())}",
        "tie_runs_deg": f"{TIE_RUNS_DEG}", "tie_runs_btw": f"{TIE_RUNS_BTW}",
        "tie_deg_lo": f"{tie_deg.min()}", "tie_deg_hi": f"{tie_deg.max()}",
        "tie_btw_lo": f"{tie_btw.min()}", "tie_btw_hi": f"{tie_btw.max()}",
        "gap_tie_lo": f"{tie_deg.min() - tie_btw.max()}", "gap_tie_hi": f"{tie_deg.max() - tie_btw.min()}",
        "common_open": f"{common_open}", "rerank_open": f"{rerank_open}",
        "rerank_overlap": f"{rerank_overlap}", "overlap_n": f"{OVERLAP}",
        "R_null_sd": f"{nb_R.std(ddof=1):.3f}",
        "tri_real": f"{sum(nx.triangles(H).values()) // 3:,}",
        "tri_null": f"{np.mean([r['triangles'] for r in null]):,.0f}",
        "half_threshold": f"{N / 2:g}",
        "drift_k": f"{real_b['half'] - 2}–{real_b['half']}",
        "drift_sizes": ", ".join(str(x) for x in sizes[real_b["half"] - 2: real_b["half"] + 1]),
        "diverge_k": f"{diverge}", "diverge_gap": f"{DIVERGE}",
        "null_start_min": f"{min(starts)}",
        "pieces_n": f"{len(pieces)}",
        "piece_sizes": ", ".join(str(len(p)) for p in pieces),
        "cascade_k": f"{drops[0][1]}", "cascade_lost": f"{drops[0][0]}",
        "cascade_before": f"{sizes[drops[0][1] - 1]}", "cascade_after": f"{sizes[drops[0][1]]}",
    }
    write("closures.json", dict(
        N=N,
        lines={k: dict(sizes=v["sizes"], order=v["order"], half=v["half"], R=round(v["R"], 4))
               for k, v in out.items()},
        random=dict(band(rand), half=rand_half),
        null_btw=dict(band(nb), half=nb_half.tolist()),
        null_deg=dict(band(nd), half=nd_half.tolist()),
        cascades=[dict(k=k, lost=l, id=v) for l, k, v in drops],
        pieces=pieces,
        headline=headline,
    ))


if __name__ == "__main__":
    main()
