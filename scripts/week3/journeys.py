# /// script
# requires-python = ">=3.12"
# dependencies = ["networkx==3.5", "pandas==2.3.3"]
# ///
"""Week 3, part 1: journeys to Spider-Man, and what closing his station does.

Run:  uv run scripts/week3/journeys.py
Out:  docs/week3/data/network.json   (the journey planner's map + every number in
                                      sections 1-3 of the page)

Two kinds of track, and we always say which one a number uses:
  two-way  = undirected. A link in either direction joins two pages. Used for the
             closures, because "is the universe still in one piece?" does not care
             which page mentions which.
  one-way  = directed, following the links as written. A journey from A to Spider-Man
             is a chain of clicks starting on A's page and ending on his.
Unreachable pairs are kept as unreachable (never as a large number): they are counted
separately and reported.
"""
import collections
import itertools

import networkx as nx

from marvel import SPIDEY, giant, label, load, write

# A station is drawn as an interchange (big ringed circle) in the planner if it is in
# the top INTERCHANGES by betweenness. 20 is a drawing choice only: about 7% of the
# 277 stations, enough that most journeys show one, few enough that it still means
# something. No number on the page depends on it.
INTERCHANGES = 20


def ring_counts(dist):
    c = collections.Counter(dist.values())
    return [c[d] for d in range(max(c) + 1)]


def journeys_through(H, v, before):
    """Close station v. For every pair of the other stations: same, longer or cut?

    `before` = all-pairs distances on the intact network (computed once by the caller).
    """
    K = H.copy()
    K.remove_node(v)
    after = dict(nx.all_pairs_shortest_path_length(K))
    others = sorted(K)
    same = longer = cut = 0
    extra = collections.Counter()
    for a, b in itertools.combinations(others, 2):
        if b not in after[a]:
            cut += 1
        elif after[a][b] > before[a][b]:
            longer += 1
            extra[after[a][b] - before[a][b]] += 1
        else:
            same += 1
    main = max(nx.connected_components(K), key=len)
    stranded = sorted(n for n in K if n not in main)
    pairs = same + longer + cut
    # mean journey among the stations that stay connected, before and after: the same
    # pairs both times, so the difference is the closure's effect alone
    aspl_before = (sum(before[a][b] for a, b in itertools.permutations(main, 2))
                   / (len(main) * (len(main) - 1)))
    return dict(same=same, longer=longer, cut=cut, pairs=pairs, extra=dict(extra),
                stranded=stranded, main=len(main), aspl_before=aspl_before,
                aspl_after=nx.average_shortest_path_length(K.subgraph(main)))


def main():
    G, names = load()
    H = giant(G)                      # 277 stations, 1421 two-way tracks
    N = H.number_of_nodes()

    # ---- centralities on the two-way network (networkx normalises betweenness by
    # the number of pairs of other nodes, (N-1)(N-2)/2, so it reads as a share) ----
    btw = nx.betweenness_centrality(H)
    btw_rank = {n: i + 1 for i, n in enumerate(sorted(btw, key=lambda n: (-btw[n], n)))}

    # ---- the map for the planner: all 303 characters, directed links ------------
    labels = {n: label(n) for n in G}
    # the node file's name column vs the page title (see marvel.label)
    renamed = sorted(n for n in G if names[n] != n.replace("_", " "))
    mismatch = [n for n in renamed if label(names[n]) != labels[n]]
    print("name column disagrees with page title:", [(n, names[n]) for n in mismatch])
    assert len(set(labels.values())) == len(labels), "two stations share a sign"
    order = sorted(G, key=lambda n: labels[n].lower())
    idx = {n: i for i, n in enumerate(order)}
    U = G.to_undirected()
    top = set(sorted(btw, key=lambda n: (-btw[n], n))[:INTERCHANGES])
    nodes = [dict(id=n, l=labels[n], i=G.in_degree(n), o=G.out_degree(n), k=U.degree(n),
                  g=int(n in H), x=int(n in top)) for n in order]
    edges = sorted([idx[a], idx[b]] for a, b in G.edges())

    # ---- journeys to and from Spider-Man ----------------------------------------
    two_way = nx.single_source_shortest_path_length(H, SPIDEY)
    to_sm = nx.single_source_shortest_path_length(G.reverse(copy=False), SPIDEY)  # A -> ... -> SM
    from_sm = nx.single_source_shortest_path_length(G, SPIDEY)                    # SM -> ... -> A

    def farthest(dist, src_to_dst):
        m = max(dist.values())
        out = []
        for n in sorted(n for n, d in dist.items() if d == m):
            a, b = (n, SPIDEY) if src_to_dst else (SPIDEY, n)
            routes = list(nx.all_shortest_paths(G, a, b))
            out.append(dict(id=n, stops=m, routes=len(routes), route=routes[0],
                            out=G.out_degree(n), inn=G.in_degree(n)))
        return out

    far_to = farthest(to_sm, True)
    far_from = farthest(from_sm, False)
    far_two = sorted(n for n, d in two_way.items() if d == max(two_way.values()))

    no_route_to = sorted(n for n in G if n not in to_sm)
    no_route_to_in_giant = [n for n in no_route_to if n in H]

    # ---- close Spider-Man ----------------------------------------------------------
    before = dict(nx.all_pairs_shortest_path_length(H))
    sm = journeys_through(H, SPIDEY, before)
    G2 = G.copy()
    G2.remove_node(SPIDEY)
    scc_before = len(max(nx.strongly_connected_components(G), key=len))
    scc_after = len(max(nx.strongly_connected_components(G2), key=len))

    # ---- every other single closure, for the disruption board ---------------------
    # For each station: the share of journeys between the other stations that get
    # longer or impossible (= pairs with no equally short detour). Same pair set as
    # betweenness, so the two numbers are directly comparable.
    single = []
    for v in sorted(H):
        r = journeys_through(H, v, before) if v != SPIDEY else sm
        single.append(dict(id=v, b=btw[v], b_rank=btw_rank[v], k=H.degree(v),
                           need=(r["longer"] + r["cut"]) / r["pairs"],
                           stranded=len(r["stranded"]), cut_off=r["stranded"]))
    single.sort(key=lambda r: (-r["b"], r["id"]))
    need_rank = sorted(single, key=lambda r: (-r["need"], r["id"]))
    for i, r in enumerate(need_rank):
        r["need_rank"] = i + 1
    strand_rank = sorted(single, key=lambda r: (-r["stranded"], -r["b"], r["id"]))

    aspl = nx.average_shortest_path_length(H)
    diam = nx.diameter(H)
    sm_b = btw[SPIDEY]
    need_sm = (sm["longer"] + sm["cut"]) / sm["pairs"]

    pct = lambda x: f"{100 * x:.1f}%"
    headline = {
        "n_all": f"{G.number_of_nodes()}", "m_all": f"{G.number_of_edges():,}",
        "n_giant": f"{N}", "m_giant": f"{H.number_of_edges():,}", "others": f"{N - 1}",
        "isolates": f"{sum(1 for n in U if U.degree(n) == 0)}",
        "island": f"{len(sorted(nx.connected_components(U), key=len)[-2])}",
        "interchanges": f"{INTERCHANGES}", "name_mismatch": f"{len(mismatch)}",
        "aspl": f"{aspl:.2f}", "diameter": f"{diam}",
        "two_way_rings": " / ".join(map(str, ring_counts(two_way)[1:])),
        "two_way_max": f"{max(two_way.values())}", "two_way_far_n": f"{len(far_two)}",
        "to_sm_reach": f"{len(to_sm) - 1}", "to_sm_max": f"{far_to[0]['stops']}",
        "to_sm_far_n": f"{len(far_to)}",
        "to_sm_rings": " / ".join(map(str, ring_counts(to_sm)[1:])),
        "no_route_to": f"{len(no_route_to)}", "no_route_to_giant": f"{len(no_route_to_in_giant)}",
        "from_sm_reach": f"{len(from_sm) - 1}", "from_sm_max": f"{max(from_sm.values())}",
        "sm_out": f"{G.out_degree(SPIDEY)}", "sm_in": f"{G.in_degree(SPIDEY)}",
        "sm_k": f"{H.degree(SPIDEY)}",
        "sm_btw": pct(sm_b), "sm_need": pct(need_sm),
        "sm_detour": pct(sm_b - need_sm),
        "sm_pairs": f"{sm['pairs']:,}", "sm_same": f"{sm['same']:,}",
        "sm_same_pct": f"{100 * sm['same'] / sm['pairs']:.0f}%",
        "sm_longer": f"{sm['longer']:,}", "sm_longer_pct": pct(sm["longer"] / sm["pairs"]),
        "sm_longer_by1": f"{sm['extra'].get(1, 0):,}",
        "sm_cut": f"{sm['cut']:,}", "sm_cut_pct": pct(sm["cut"] / sm["pairs"]),
        "sm_stranded": f"{len(sm['stranded'])}", "sm_main": f"{sm['main']}",
        "aspl_main_before": f"{sm['aspl_before']:.2f}", "aspl_after": f"{sm['aspl_after']:.2f}",
        "scc_before": f"{scc_before}", "scc_after": f"{scc_after}",
        "strand2_name": labels[strand_rank[1]["id"]], "strand2_n": f"{strand_rank[1]['stranded']}",
        "need_top_name": labels[need_rank[0]["id"]],
    }
    print("\n".join(f"  {k:22s} {v}" for k, v in headline.items()))
    print("stranded by closing SM:", sm["stranded"])
    print("farthest one-way to SM:", [(f["id"], f["routes"], f["out"]) for f in far_to])
    print("top single closures by need:", [(r["id"], round(r["need"], 4), r["b_rank"]) for r in need_rank[:8]])

    write("network.json", dict(
        nodes=nodes, edges=edges,
        spidey=idx[SPIDEY],
        rings=dict(two_way=ring_counts(two_way), to_sm=ring_counts(to_sm),
                   from_sm=ring_counts(from_sm)),
        far=dict(two_way=[idx[n] for n in far_two],
                 to_sm=[dict(f, id=idx[f["id"]], route=[idx[x] for x in f["route"]]) for f in far_to],
                 from_sm=[dict(f, id=idx[f["id"]], route=[idx[x] for x in f["route"]]) for f in far_from]),
        sm_close=dict(stranded=[idx[n] for n in sm["stranded"]], same=sm["same"],
                      longer=sm["longer"], cut=sm["cut"], pairs=sm["pairs"],
                      extra=sm["extra"]),
        board=[dict(r, id=idx[r["id"]], cut_off=[idx[x] for x in r["cut_off"]]) for r in single[:10]],
        headline=headline,
    ))


if __name__ == "__main__":
    main()
