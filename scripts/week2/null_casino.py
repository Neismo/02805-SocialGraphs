# /// script
# requires-python = ">=3.12"
# dependencies = ["networkx==3.7", "pandas>=2.2", "numpy>=2.0"]
# ///
"""
Week 2 go-nuts: the Null Model Casino.

Question: which properties of the Marvel network survive a degree-preserving shuffle,
and which die?

The "house" is the null model. It keeps every character's degree (their stack of chips)
and reshuffles who is linked to whom. We deal N shuffled decks, measure eight properties
on every one of them, and ask where the real network's value sits in that pile.

Three decks, because the properties live on different networks, and each property is
compared against shuffles of exactly the network it is measured on:
  * DIRECTED deck (reciprocity only). 303 nodes, 1,784 links A -> B. The shuffle keeps
    every node's in-degree AND out-degree. Reciprocity only exists for directed links.
  * UNDIRECTED deck (six properties). A -- B if either article links the other:
    303 nodes, 1,434 links, all characters (isolates included), so that "islands" can be
    measured. The shuffle keeps every node's degree.
  * GIANT deck (mean distance only). Distance only exists inside one connected piece, and
    Marvel's is measured on its 277-character giant component (1,421 links). So the house
    shuffles that giant on its own, as the course's shuffle explorable does. Shuffling the
    whole network instead lets the house's giant swallow the nine-character island
    (~286 characters), and those extra edge-of-network characters stretch the house's
    paths: a comparison of two different node sets. We keep that mismatched version as a
    side result ("distance_whole_network") because it is what our first version reported.

Usage:  uv run scripts/week2/null_casino.py
Writes: docs/week2/data/casino.json   (everything the page shows about the shuffle test)
"""

import json
import random
import time
from pathlib import Path

import networkx as nx
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "docs" / "data"  # the frozen week-1 snapshot (byte-identical to the course copy)
OUT = ROOT / "docs" / "week2" / "data" / "casino.json"

N_SHUFFLES = 1000      # ensemble size: 1000 shuffled decks per null. With 1000 deals the
                       # smallest possible empirical p is 1/1001 ~ 0.001.
SWAPS_PER_LINK = 10    # successful swaps per shuffle = 10 x number of links (the course's
                       # rule of thumb; checked against 20 x in check_casino.py)
SEED = 2026            # shuffle i of the undirected deck uses seed SEED + i,
DIRECTED_SEED_OFFSET = 100_000  # shuffle i of the directed deck uses SEED + 100000 + i
ER_SEED_OFFSET = 200_000        # random network i of the ER table uses SEED + 200000 + i
GIANT_SEED_OFFSET = 300_000     # shuffle i of the giant-component deck uses SEED + 300000 + i
ALPHA_ONE_SIDED = 0.025  # "beats the house" if fewer than 2.5% of the deals reach the real
                         # value in its direction, i.e. it lies outside the middle 95%.


# ---------------------------------------------------------------- loading
def load_marvel():
    """The course's loading snippet: add every node BEFORE the edges (17 isolates)."""
    nodes = pd.read_csv(DATA / "week1_nodes.tsv", sep="\t", comment="#", quoting=3)
    edges = pd.read_csv(DATA / "week1_edges.tsv", sep="\t", comment="#", names=["source", "target"])
    D = nx.DiGraph()
    D.add_nodes_from(nodes.node_id)
    D.add_edges_from(edges.itertuples(index=False))
    names = dict(zip(nodes.node_id, nodes.name))
    return D, names


# ---------------------------------------------------------------- the two shuffles
def shuffle_undirected(U, seed, swaps_per_link=SWAPS_PER_LINK):
    """Degree-preserving double-edge swap: u-v, x-y  ->  u-x, v-y.
    networkx rejects any swap that would create a self-loop or a duplicate link, and
    `nswap` counts SUCCESSFUL swaps. max_tries is only a safety cap."""
    H = U.copy()
    m = H.number_of_edges()
    nx.double_edge_swap(H, nswap=swaps_per_link * m, max_tries=1000 * m, seed=seed)
    return H


def shuffle_directed(D, seed, swaps_per_link=SWAPS_PER_LINK):
    """In/out-degree-preserving swap (Maslov & Sneppen 2002), the one the course's
    shuffle explorable uses: pick two links a->b and c->d at random, rewire them to
    a->d and c->b. Every node keeps its out-degree (a, c still send one link each) and
    its in-degree (b, d still receive one each). Swaps that would make a self-loop or a
    link that already exists are rejected and do not count."""
    rng = random.Random(seed)
    edges = list(D.edges())
    present = set(edges)
    m = len(edges)
    done = 0
    while done < swaps_per_link * m:
        i, j = rng.randrange(m), rng.randrange(m)
        (a, b), (c, d) = edges[i], edges[j]
        if a == c or b == d:              # same tail or same head: swapping changes nothing
            continue
        if a == d or c == b:              # would create a self-loop
            continue
        if (a, d) in present or (c, b) in present:  # would duplicate an existing link
            continue
        present -= {(a, b), (c, d)}
        present |= {(a, d), (c, b)}
        edges[i], edges[j] = (a, d), (c, b)
        done += 1
    H = nx.DiGraph()
    H.add_nodes_from(D.nodes())
    H.add_edges_from(edges)
    return H


# ---------------------------------------------------------------- the eight properties
def largest_component(U):
    return max(nx.connected_components(U), key=len)


def reciprocity(D):
    """Fraction of directed links A->B whose reverse B->A also exists."""
    return nx.overall_reciprocity(D)


def clustering(U):
    """Average local clustering C over all 303 nodes (C_i = 0 when k_i < 2, as on the
    course page)."""
    return nx.average_clustering(U)


def mean_distance(U):
    """Mean shortest-path length between pairs in the largest connected component."""
    return nx.average_shortest_path_length(U.subgraph(largest_component(U)))


def stranded(U):
    """Characters who HAVE links but are not in the largest component (the islands)."""
    giant = largest_component(U)
    return sum(1 for v in U if U.degree(v) > 0 and v not in giant)


def isolates(U):
    """Characters with no link at all. Degree 0 is part of the degree sequence."""
    return nx.number_of_isolates(U)


def hub_share(U):
    """The biggest hub's share of all links: max degree / number of links."""
    return max(d for _, d in U.degree()) / U.number_of_edges()


def friend_degree(U):
    """Friendship paradox, the course's sampling version: pick a random character with at
    least one link, then a random one of their friends. This is the expected degree of
    that friend = mean over characters (k > 0) of the mean degree of their neighbours."""
    knn = nx.average_neighbor_degree(U)
    return float(np.mean([knn[v] for v in U if U.degree(v) > 0]))


def assortativity(U):
    """Degree assortativity r: do hubs link to hubs (r > 0) or to small nodes (r < 0)?"""
    return nx.degree_assortativity_coefficient(U)


# id, label, which deck, function
PROPERTIES = [
    ("reciprocity", "Reciprocity", "directed", reciprocity),
    ("clustering", "Average clustering C", "undirected", clustering),
    ("stranded", "Stranded characters (islands)", "undirected", stranded),
    ("distance", "Mean distance (giant component)", "giant", mean_distance),
    ("assortativity", "Degree assortativity r", "undirected", assortativity),
    ("friend_degree", "Mean degree of a random friend", "undirected", friend_degree),
    ("hub_share", "Biggest hub's share of links", "undirected", hub_share),
    ("isolates", "Isolated characters", "undirected", isolates),
]


# ---------------------------------------------------------------- shuffle-test statistics
def shuffle_test(real, null):
    null = np.asarray(null, dtype=float)
    mean, sd = float(null.mean()), float(null.std(ddof=1))
    fixed = bool(np.all(null == real))  # the shuffle cannot move it at all
    above = real >= mean
    # one-sided empirical p in the direction the real value lies, as in the course's
    # explorable: (1 + deals at least as extreme) / (1 + deals), so it is never 0.
    extreme = int(np.sum(null >= real) if above else np.sum(null <= real))
    p = (1 + extreme) / (1 + len(null))
    z = (real - mean) / sd if sd > 0 else None  # undefined when the house never varies
    if fixed:
        verdict = "fixed"        # dealt by the rules: identical in every shuffle
    elif extreme / len(null) < ALPHA_ONE_SIDED:
        verdict = "dies"         # the real value lies outside the middle 95% of the deals
    else:
        verdict = "survives"     # the house deals values like the real one
    return {
        "null_mean": mean, "null_sd": sd, "z": z, "p": p, "extreme": extreme,
        "direction": "above" if above else "below",
        "q025": float(np.quantile(null, 0.025)), "q975": float(np.quantile(null, 0.975)),
        "null_min": float(null.min()), "null_max": float(null.max()),
        "verdict": verdict,
    }


# ---------------------------------------------------------------- main
def main():
    t0 = time.time()
    D, names = load_marvel()
    U = D.to_undirected()  # A -- B if A -> B or B -> A
    assert (D.number_of_nodes(), D.number_of_edges()) == (303, 1784)
    assert U.number_of_edges() == 1434

    deg_u = dict(U.degree())
    deg_in, deg_out = dict(D.in_degree()), dict(D.out_degree())
    links_u = {frozenset(e) for e in U.edges()}
    links_d = set(D.edges())

    G = U.subgraph(largest_component(U)).copy()  # the giant component, 277 characters
    deg_g = dict(G.degree())
    real = {pid: f({"directed": D, "undirected": U, "giant": G}[deck]) for pid, _, deck, f in PROPERTIES}
    null = {pid: [] for pid, *_ in PROPERTIES}
    whole_dist, whole_giant = [], []  # distance on the whole-network deck (mismatched; side result)

    # what every shuffle is checked for (counted, and asserted: a broken deck stops the run)
    ok = {"undirected_degrees": 0, "directed_in_out_degrees": 0, "giant_degrees": 0,
          "no_selfloops": 0, "link_count": 0}
    kept_u, kept_d = [], []  # fraction of the real links still in place after a shuffle

    for i in range(N_SHUFFLES):
        Hu = shuffle_undirected(U, seed=SEED + i)
        Hd = shuffle_directed(D, seed=SEED + DIRECTED_SEED_OFFSET + i)
        Hg = shuffle_undirected(G, seed=SEED + GIANT_SEED_OFFSET + i)

        # --- the deck check: every node, not just the sorted sequence
        assert dict(Hu.degree()) == deg_u, f"undirected shuffle {i} changed a degree"
        assert dict(Hd.in_degree()) == deg_in and dict(Hd.out_degree()) == deg_out, \
            f"directed shuffle {i} changed an in- or out-degree"
        assert dict(Hg.degree()) == deg_g, f"giant shuffle {i} changed a degree"
        assert sum(nx.number_of_selfloops(H) for H in (Hu, Hd, Hg)) == 0
        assert Hu.number_of_edges() == U.number_of_edges()
        assert Hd.number_of_edges() == D.number_of_edges()
        assert Hg.number_of_edges() == G.number_of_edges()
        ok["undirected_degrees"] += 1
        ok["directed_in_out_degrees"] += 1
        ok["giant_degrees"] += 1
        ok["no_selfloops"] += 1
        ok["link_count"] += 1
        kept_u.append(len(links_u & {frozenset(e) for e in Hu.edges()}) / len(links_u))
        kept_d.append(len(links_d & set(Hd.edges())) / len(links_d))

        for pid, _, deck, f in PROPERTIES:
            null[pid].append(f({"directed": Hd, "undirected": Hu, "giant": Hg}[deck]))
        whole_dist.append(mean_distance(Hu))
        whole_giant.append(len(largest_component(Hu)))
        if (i + 1) % 100 == 0:
            print(f"  {i + 1}/{N_SHUFFLES} shuffles  ({time.time() - t0:.0f}s)", flush=True)

    # ---- the table down the street: Erdos-Renyi G(n, m). It keeps n and m but NOT the
    # degrees, so the hubs are gone too. It is not the test; it is the comparison that tells
    # us what a survivor of the degree-preserving shuffle owes to the degree sequence.
    # Every undirected property, distance included, is read off the whole G(n, m) network
    # (distance inside its giant, which is nearly all of it): the course page's random network.
    er = {pid: [] for pid, *_ in PROPERTIES}
    n = D.number_of_nodes()
    for i in range(N_SHUFFLES):
        Eu = nx.gnm_random_graph(n, U.number_of_edges(), seed=SEED + ER_SEED_OFFSET + i)
        Ed = nx.gnm_random_graph(n, D.number_of_edges(), seed=SEED + ER_SEED_OFFSET + i,
                                 directed=True)  # no self-loops, no duplicate links
        for pid, _, deck, f in PROPERTIES:
            er[pid].append(f(Ed if deck == "directed" else Eu))
    print(f"  ER table done ({time.time() - t0:.0f}s)")

    comps = sorted(nx.connected_components(U), key=len, reverse=True)
    island = sorted(comps[1])
    hub = max(deg_u, key=deg_u.get)

    props = []
    print(f"\n{'property':34s} {'real':>9s} {'house mean':>11s} {'sd':>8s} {'z':>7s} {'p':>7s}  verdict   ER mean")
    for pid, label, deck, _ in PROPERTIES:
        st = shuffle_test(real[pid], null[pid])
        props.append({"id": pid, "label": label, "deck": deck, "real": real[pid], **st,
                      "er_mean": float(np.mean(er[pid])), "er_sd": float(np.std(er[pid], ddof=1)),
                      "null": [round(float(x), 6) for x in null[pid]]})
        z = f"{st['z']:.1f}" if st["z"] is not None else "-"
        print(f"{label:34s} {real[pid]:9.4f} {st['null_mean']:11.4f} {st['null_sd']:8.4f} "
              f"{z:>7s} {st['p']:7.4f}  {st['verdict']:9s} {np.mean(er[pid]):.4f}")

    out = {
        "meta": {
            "question": "Which properties of the Marvel network survive a degree-preserving shuffle?",
            "n_shuffles": N_SHUFFLES, "swaps_per_link": SWAPS_PER_LINK,
            "swaps_undirected": SWAPS_PER_LINK * U.number_of_edges(),
            "swaps_directed": SWAPS_PER_LINK * D.number_of_edges(),
            "seed": SEED, "directed_seed_offset": DIRECTED_SEED_OFFSET,
            "er_seed_offset": ER_SEED_OFFSET, "giant_seed_offset": GIANT_SEED_OFFSET,
            "swaps_giant": SWAPS_PER_LINK * G.number_of_edges(),
            "alpha_one_sided": ALPHA_ONE_SIDED,
            "networkx": nx.__version__, "numpy": np.__version__,
            "runtime_s": round(time.time() - t0, 1),
        },
        "network": {
            "n": D.number_of_nodes(), "m_directed": D.number_of_edges(),
            "m_undirected": U.number_of_edges(), "m_giant": G.number_of_edges(),
            "n_components": len(comps), "giant_size": len(comps[0]),
            "island": [names[v] for v in island], "island_ids": island,
            "island_internal_links": U.subgraph(island).number_of_edges(),
            "hub": names[hub], "hub_degree": deg_u[hub],
            "mean_degree": 2 * U.number_of_edges() / U.number_of_nodes(),
            "mean_degree_linked": float(np.mean([k for k in deg_u.values() if k > 0])),
        },
        "deck_checks": {
            **ok, "of": N_SHUFFLES,
            "kept_undirected_mean": float(np.mean(kept_u)), "kept_undirected_max": float(np.max(kept_u)),
            "kept_directed_mean": float(np.mean(kept_d)), "kept_directed_max": float(np.max(kept_d)),
        },
        "properties": props,
        # the mismatched comparison our first version made: distance on the whole-network deck
        "distance_whole_network": {
            "real": real["distance"], **shuffle_test(real["distance"], whole_dist),
            "null_giant_mean": float(np.mean(whole_giant)), "real_giant": G.number_of_nodes(),
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1))
    wd = out["distance_whole_network"]
    print(f"distance on the whole-network deck (mismatched): house {wd['null_mean']:.4f} ± "
          f"{wd['null_sd']:.4f}, z {wd['z']:.1f}, p {wd['p']:.4f}, house giant {wd['null_giant_mean']:.1f}")
    print(f"\ndeck checks passed on {ok['undirected_degrees']}/{N_SHUFFLES} undirected, "
          f"{ok['giant_degrees']}/{N_SHUFFLES} giant and "
          f"{ok['directed_in_out_degrees']}/{N_SHUFFLES} directed shuffles")
    print(f"real links still in place after a shuffle: undirected {np.mean(kept_u):.1%}, "
          f"directed {np.mean(kept_d):.1%}")
    print(f"wrote {OUT.relative_to(ROOT)}  ({OUT.stat().st_size / 1024:.0f} kB, {time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
