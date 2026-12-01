# /// script
# requires-python = ">=3.12"
# dependencies = ["networkx==3.5", "pandas==2.3.3", "numpy==2.3.4", "igraph==0.11.9"]
# ///
"""Week 3, part 3: every headline number, a second independent way.

Run AFTER journeys.py and closures.py:  uv run scripts/week3/checks.py
Out: docs/week3/data/checks.json, and a PASS/FAIL line per check on stdout.

Second ways used here (none of them calls the networkx function that made the number):
  * our own breadth-first search (a deque and a dict, ~10 lines)
  * igraph, a separate C library, for betweenness and for the re-ranked attack
  * counting shortest paths sigma_st by BFS and testing the definition directly
  * union-find (adding stations back in reverse order) for every closure curve
  * the course's week-3 page, which publishes several of the same numbers
  * by hand: the five stranded stations' neighbour lists
"""
import collections
import csv
import json
from math import comb
from urllib.parse import unquote

import igraph as ig
import networkx as nx
import numpy as np

from closures import halving, uf_curve
from marvel import DATA, OUT, SPIDEY, giant, load

RESULTS = []


def check(name, how, got, want, tol=0):
    ok = abs(got - want) <= tol if isinstance(want, (int, float)) else got == want
    RESULTS.append(dict(name=name, how=how, got=str(got), want=str(want), ok=bool(ok)))
    short = lambda x: (str(x)[:60] + " ...") if len(str(x)) > 60 else str(x)
    print(f"{'PASS' if ok else 'FAIL'}  {name}: {short(got)} vs {short(want)}  [{how}]")


def bfs(adj, src):
    """Plain breadth-first search: distance and number of shortest paths from src."""
    dist, sigma = {src: 0}, {src: 1}
    queue = collections.deque([src])
    while queue:
        v = queue.popleft()
        for w in adj[v]:
            if w not in dist:
                dist[w] = dist[v] + 1
                sigma[w] = 0
                queue.append(w)
            if dist[w] == dist[v] + 1:
                sigma[w] += sigma[v]
    return dist, sigma


def main():
    net = json.loads((OUT / "network.json").read_text())
    clo = json.loads((OUT / "closures.json").read_text())
    nodes = [n["id"] for n in net["nodes"]]
    G, _ = load()
    H = giant(G)
    N = len(H)
    adj = {v: list(H[v]) for v in H}

    # ---- 0. station names: which column names the page the links point at? --------
    # columns: node_id, name, wikidata_id, url, description
    with open(DATA / "week1_nodes.tsv", newline="") as f:
        rows = [r for r in csv.reader((l for l in f if not l.startswith("#")), delimiter="\t",
                                      quoting=csv.QUOTE_NONE)][1:]
    # 4 URLs percent-encode an apostrophe (Ch%27od), so decode before comparing
    title = {r[0]: unquote(r[3].split("/wiki/")[1]).replace("_", " ") for r in rows}
    check("every node's URL is its node_id's page", "csv module, URL decoded",
          all(title[r[0]] == r[0].replace("_", " ") for r in rows) and len(rows) == 303, True)
    # a name is "the same title" if it equals the URL's title, or the title is that name
    # plus a disambiguator in brackets ("Hulk" for "Hulk (comics)")
    odd = [r[0] for r in rows if r[1] != title[r[0]] and not title[r[0]].startswith(r[1] + " (")]
    print("  name column differs from the page title:", odd)
    check("rows whose name column is a different title", "csv module + URL vs journeys.py's regex",
          len(odd), int(net["headline"]["name_mismatch"]))

    # ---- 1. distances, own BFS vs networkx vs the course page --------------------
    d_sm, _ = bfs(adj, SPIDEY)
    rings = [sum(1 for d in d_sm.values() if d == r) for r in range(4)]
    check("rings around Spider-Man (two-way)", "own BFS vs networkx",
          rings, net["rings"]["two_way"])
    check("ring 1 / ring 2 sizes", "course week-3 page: 106 and 152",
          rings[1:3], [106, 152])
    all_d = {v: bfs(adj, v)[0] for v in H}
    tot = sum(d for v in H for d in all_d[v].values())
    aspl = tot / (N * (N - 1))
    check("mean journey <d>", "own BFS, all pairs", round(aspl, 2), float(net["headline"]["aspl"]))
    check("mean journey <d>", "course week-3 page: 2.67", round(aspl, 2), 2.67)
    check("diameter", "own BFS vs course page: 6", max(max(d.values()) for d in all_d.values()), 6)

    # ---- 2. one-way journeys ------------------------------------------------------
    radj = collections.defaultdict(list)          # reversed arrows: who links TO v
    fadj = collections.defaultdict(list)
    for a, b in G.edges():
        radj[b].append(a)
        fadj[a].append(b)
    to_sm, _ = bfs(radj, SPIDEY)
    from_sm, _ = bfs(fadj, SPIDEY)
    check("characters with a one-way route to Spider-Man", "own BFS on reversed arrows vs nx.ancestors",
          len(to_sm) - 1, len(nx.ancestors(G, SPIDEY)))
    check("longest one-way journey to Spider-Man", "own BFS", max(to_sm.values()),
          int(net["headline"]["to_sm_max"]))
    check("reachable from Spider-Man's page", "own BFS vs course page: 230", len(from_sm) - 1, 230)
    check("largest strongly connected component", "course page: 229",
          len(max(nx.strongly_connected_components(G), key=len)), 229)
    for f in net["far"]["to_sm"]:
        name = nodes[f["id"]]
        check(f"{name} links out to exactly one character", "count its page's links",
              len(fadj[name]), 1)

    # ---- 3. betweenness three ways --------------------------------------------------
    gi = ig.Graph.from_networkx(H)
    names = gi.vs["_nx_name"]
    pairs = comb(N - 1, 2)
    b_ig = dict(zip(names, (b / pairs for b in gi.betweenness(directed=False))))
    b_nx = nx.betweenness_centrality(H)
    check("Spider-Man betweenness", "networkx vs igraph", round(b_nx[SPIDEY], 6), round(b_ig[SPIDEY], 6))
    # definition, by path counting: sum over pairs of sigma_st(v)/sigma_st
    sig = {v: bfs(adj, v)[1] for v in H}
    dsm, ssm = all_d[SPIDEY], sig[SPIDEY]
    share = need = 0
    others = [v for v in H if v != SPIDEY]
    for i, s in enumerate(others):
        for t in others[i + 1:]:
            if dsm[s] + dsm[t] == all_d[s][t]:            # SM lies on a shortest s-t path
                through = ssm[s] * ssm[t]                # sigma_s,SM * sigma_SM,t
                share += through / sig[s][t]
                need += through == sig[s][t]             # ... on ALL of them: no detour
    check("Spider-Man betweenness", "path counting from the definition", round(share / pairs, 6),
          round(b_nx[SPIDEY], 6))

    # ---- 4. closing Spider-Man --------------------------------------------------------
    stranded = [nodes[i] for i in net["sm_close"]["stranded"]]
    check("stranded stations each have Spider-Man as their only neighbour", "by hand, neighbour lists",
          all(set(H[s]) == {SPIDEY} for s in stranded) and len(stranded) == 5, True)
    check("journeys cut", "arithmetic: 5 x 271 + C(5,2)",
          net["sm_close"]["cut"], 5 * (N - 1 - 5) + comb(5, 2))
    check("journeys that need Spider-Man (longer + cut)", "path counting: all shortest paths via him",
          need, net["sm_close"]["longer"] + net["sm_close"]["cut"])
    # mean journey among the 271 that stay connected, before the closure: own BFS distances
    main = [v for v in H if v != SPIDEY and v not in stranded]
    m_before = sum(all_d[a][b] for a in main for b in main if a != b) / (len(main) * (len(main) - 1))
    check("mean journey among the stations that stay connected, before closing", "own BFS, all pairs",
          round(m_before, 2), float(net["headline"]["aspl_main_before"]))
    # the largest strongly connected component loses only Spider-Man: as reachability sets
    # (descendants and ancestors of a member), not nx.strongly_connected_components
    scc = lambda D, v: (nx.descendants(D, v) | {v}) & (nx.ancestors(D, v) | {v})
    G2 = G.copy()
    G2.remove_node(SPIDEY)
    check("closing Spider-Man removes only him from the largest SCC", "reachability sets via Hulk",
          scc(G, SPIDEY) - scc(G2, "Hulk") == {SPIDEY} and len(scc(G2, "Hulk")) == int(net["headline"]["scc_after"]), True)
    # and the same for the whole disruption board
    for row in net["board"]:
        v = nodes[row["id"]]
        dv, sv = all_d[v], sig[v]
        rest = [u for u in H if u != v]
        c = sum(1 for i, s in enumerate(rest) for t in rest[i + 1:]
                if dv[s] + dv[t] == all_d[s][t] and sv[s] * sv[t] == sig[s][t])
        check(f"{v}: share needing it", "path counting vs closing it", round(c / pairs, 6),
              round(row["need"], 6))

    # ---- 5. closure curves -------------------------------------------------------------
    for name, line in clo["lines"].items():
        check(f"{name} curve: identical at all {N + 1} steps", "union-find vs networkx",
              uf_curve(H, line["order"]) == line["sizes"], True)
    # re-ranked betweenness attack, with igraph doing the betweenness
    K, order, sizes = gi.copy(), [], [N]
    while K.vcount():
        b = K.betweenness(directed=False)
        nm = K.vs["_nx_name"]
        v = min(range(K.vcount()), key=lambda i: (-round(b[i], 9), nm[i]))
        order.append(nm[v])
        K.delete_vertices(v)
        sizes.append(max(K.connected_components().sizes(), default=0))
    real = clo["lines"]["betweenness_rerank"]
    check("re-ranked betweenness: split in half after", "igraph re-run of the whole attack",
          halving(sizes, N), real["half"])
    same = next((k for k, (a, b) in enumerate(zip(order, real["order"])) if a != b), len(order))
    check("re-ranked betweenness: same closing order up to the split", "igraph vs networkx",
          same >= real["half"], True)

    # random tie-breaks never move the betweenness split (the page says "in all runs")
    hc = clo["headline"]
    check("re-ranked betweenness with random tie-breaks: always the same split", "closures.py tie runs",
          (hc["tie_btw_lo"], hc["tie_btw_hi"]), (hc["half_btw_rerank"], hc["half_btw_rerank"]))

    # ---- 6. the null ------------------------------------------------------------------
    R = H.copy()
    nx.double_edge_swap(R, nswap=10 * R.number_of_edges(), max_tries=1000 * R.number_of_edges(), seed=0)
    check("shuffle keeps every station's degree", "compare degree of each node",
          all(R.degree(v) == H.degree(v) for v in H), True)
    tri_real, tri_shuf = sum(nx.triangles(H).values()) // 3, sum(nx.triangles(R).values()) // 3
    check("shuffle actually mixed (triangles drop)", f"triangles {tri_real} real vs {tri_shuf} shuffled",
          tri_shuf < 0.8 * tri_real, True)
    check("triangles in the real network", "course page: 1,835", tri_real, 1835)

    OUT.joinpath("checks.json").write_text(json.dumps(RESULTS, indent=1))
    bad = [r for r in RESULTS if not r["ok"]]
    print(f"\n{len(RESULTS) - len(bad)}/{len(RESULTS)} checks pass")
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
