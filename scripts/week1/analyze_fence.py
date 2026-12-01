# /// script
# requires-python = ">=3.12"
# dependencies = ["networkx>=3.4", "pandas>=2.2"]
# ///
"""Every number on docs/week1/index.html comes out of this script.

Inputs  docs/data/week1_nodes.tsv, week1_edges.tsv   the course snapshot (303 nodes, 1,784 links)
        scripts/week1/out/*                           from fetch_fence.py and check_links_mwparser.py
                                                      (no network needed here)
Output  docs/week1/data.json

Run:    uv run scripts/week1/analyze_fence.py

Choices, stated once:
  * Components are WEAKLY connected components of the directed graph (a link in either
    direction joins two pages) -- the reading behind the course's "277 + 9 + 17".
  * An isolate is a node with in-degree 0 AND out-degree 0 in the snapshot.
  * "Opened folder" = the 303 roster pages plus the articles in the 7 character subcategories
    one level down (fetch_fence.opens_subcat), all read as they stood on 2026-08-26.
  * "Degree" in the figure counts distinct neighbours, whichever way the link points
    (undirected degree), because a component does not care about direction either.
"""
import json
import re
from pathlib import Path

import networkx as nx
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
OUT = HERE / "out"
DOCS = REPO / "docs" / "week1"


def load_snapshot():
    nodes = pd.read_csv(REPO / "docs/data/week1_nodes.tsv", sep="\t", comment="#", quoting=3)
    edges = pd.read_csv(REPO / "docs/data/week1_edges.tsv", sep="\t", comment="#",
                        names=["source", "target"])
    G = nx.DiGraph()
    G.add_nodes_from(nodes.node_id)             # nodes first, or the 17 isolates vanish
    G.add_edges_from(edges.itertuples(index=False))
    return G, edges


def load_opened():
    nodes = pd.read_csv(OUT / "fence_nodes.tsv", sep="\t", keep_default_na=False)
    edges = pd.read_csv(OUT / "fence_edges.tsv", sep="\t")
    F = nx.DiGraph()
    F.add_nodes_from(nodes.node_id)
    F.add_edges_from(edges.itertuples(index=False))
    return F, nodes.set_index("node_id"), edges


def components(G):
    return sorted(nx.weakly_connected_components(G), key=len, reverse=True)


def neighbours(G, n):
    return set(G.successors(n)) | set(G.predecessors(n))


def components_by_hand(nodes, links):
    """Second way to count components: union-find on the raw link list, no networkx."""
    boss = {n: n for n in nodes}

    def find(n):
        while boss[n] != n:
            boss[n] = boss[boss[n]]
            n = boss[n]
        return n

    for s, t in links:
        boss[find(s)] = find(t)
    sizes = {}
    for n in nodes:
        sizes[find(n)] = sizes.get(find(n), 0) + 1
    return sorted(sizes.values(), reverse=True)


def main():
    G, snap_edges = load_snapshot()
    F, info, fence_edges = load_opened()
    meta = json.loads((OUT / "fence_meta.json").read_text())
    since = pd.read_csv(OUT / "since.tsv", sep="\t").set_index("node_id")
    evidence = pd.read_csv(OUT / "evidence.tsv", sep="\t", keep_default_na=False)
    roster = set(G)
    assert roster <= set(F), "every roster page should be in the opened folder"
    name = lambda n: info.loc[n, "title"]            # noqa: E731
    print(f"snapshot  G: {G.number_of_nodes()} nodes, {G.number_of_edges()} links")
    print(f"opened    F: {F.number_of_nodes()} nodes, {F.number_of_edges()} links")

    # ------------------------------------------------------- check 1: our extractor
    # Re-derive the roster->roster links from the August wiki-source and compare, link by
    # link, with the course's snapshot. Same pages, same day -> they should agree.
    snap = set(snap_edges.itertuples(index=False, name=None))
    ours = {(s, t) for s, t in fence_edges.itertuples(index=False, name=None)
            if s in roster and t in roster}
    both, only_snap, only_ours = snap & ours, sorted(snap - ours), sorted(ours - snap)
    print(f"check 1 roster->roster: snapshot {len(snap)}, ours {len(ours)}, both {len(both)}, "
          f"only snapshot {len(only_snap)}, only ours {len(only_ours)}")
    for e in only_snap[:20]:
        print("   only in snapshot:", e)
    for e in only_ours[:20]:
        print("   only in ours:    ", e)
    assert not only_snap and not only_ours, "our link reader disagrees with the course file"

    # ------------------------------------------------------- check 1b: a second link reader
    # check_links_mwparser.py re-reads every August text with a real wikitext parser.
    second = json.loads((OUT / "check_links.json").read_text())
    print(f"check 1b regex vs parser: {second['regex_links']} vs {second['parser_links']} links, "
          f"only regex {second['only_regex']}, only parser {second['only_parser']}")
    assert second["regex_links"] == F.number_of_edges(), "check_links.json is stale: re-run it"
    assert not second["only_regex"] and not second["only_parser"]

    # ------------------------------------------------------- the snapshot's outsiders
    comps_G = components(G)
    giant_G = comps_G[0]
    isolates = sorted(nx.isolates(G))
    # check 2: a node is isolated iff its id never appears in the edge file
    assert isolates == sorted(roster - set(snap_edges.source) - set(snap_edges.target))
    island = sorted(comps_G[1])
    outsiders = sorted(roster - giant_G)
    assert len(outsiders) == len(isolates) + len(island)
    print(f"snapshot components: {[len(c) for c in comps_G[:3]]}... ({len(comps_G)} in all); "
          f"{len(isolates)} isolates, island of {len(island)}")

    # ------------------------------------------------------- the opened folder
    comps_F = components(F)
    giant_F = comps_F[0]
    behind = set(F) - roster
    print(f"opened components: {[len(c) for c in comps_F[:4]]}... ({len(comps_F)} in all), "
          f"isolates {sum(1 for _ in nx.isolates(F))}")
    assert giant_G <= giant_F, "opening the folder can only grow the giant component"
    # check 3: the component sizes again, by hand
    assert components_by_hand(G, G.edges()) == [len(c) for c in comps_G]
    assert components_by_hand(F, F.edges()) == [len(c) for c in comps_F]
    # check 4: every page's text is from on or before the snapshot date
    assert (info.august_timestamp <= meta["snapshot_end"]).all()
    loner_mentions = pd.read_csv(OUT / "loner_mentions.tsv", sep="\t")

    rows = []
    for n in outsiders:
        before, after = neighbours(G, n), neighbours(F, n)
        status = None
        if n in since.index:
            s = since.loc[n]
            status = {"what": s.what, "to": s.to, "on": s.on}
        rows.append({
            "id": n, "name": name(n),
            "group": "isolate" if n in isolates else "island",
            "k_before": len(before), "k_after": len(after),
            "new": sorted(name(m) for m in after - before),
            "new_out": sorted(name(m) for m in set(F.successors(n)) - before),
            "new_in": sorted(name(m) for m in set(F.predecessors(n)) - before),
            "joins_giant": n in giant_F,
            "debut": None if info.loc[n, "debut_year"] == "" else int(float(info.loc[n, "debut_year"])),
            "today": status,
        })
    rows.sort(key=lambda r: (r["group"] != "isolate", -r["k_after"], r["name"]))
    iso_rows = [r for r in rows if r["group"] == "isolate"]
    reconnected = [r for r in iso_rows if r["k_after"] > 0]
    joined = [r for r in iso_rows if r["joins_giant"]]
    # an isolate had no roster neighbour, so everything it gains must come from behind the fence
    assert all(m not in roster for n in isolates for m in neighbours(F, n))
    print(f"isolates with >=1 neighbour once the folder is opened: {len(reconnected)}/{len(iso_rows)};"
          f" now inside the giant component: {len(joined)}")
    for r in rows:
        print(f"  {r['group']:7s} {r['name']:30s} k {r['k_before']}->{r['k_after']:2d} "
              f"giant={r['joins_giant']!s:5s} debut={r['debut']} today={r['today']}  new={r['new'][:5]}")

    # ------------------------------------------------------- who stands behind the fence
    kin_F = dict(F.in_degree())
    from_roster = {n: sum(1 for p in F.predecessors(n) if p in roster) for n in F}
    top_behind = sorted(behind, key=lambda n: (-from_roster[n], name(n)))[:12]
    board = sorted(F, key=lambda n: (-kin_F[n], name(n)))[:12]
    spidey = "Spider-Man"
    spidey_rank = 1 + sum(1 for n in F if kin_F[n] > kin_F[spidey])
    print("behind the fence, most linked-to by roster pages:")
    for n in top_behind:
        print(f"  {name(n):32s} {from_roster[n]:3d} roster pages link here (in-degree in F {kin_F[n]})")
    print(f"Spider-Man in-degree: snapshot {G.in_degree(spidey)}, opened {kin_F[spidey]}, "
          f"rank {spidey_rank} in the opened folder")
    links_to_behind = sum(1 for s, t in F.edges() if s in roster and t in behind)
    print(f"links from roster pages to pages behind the fence: {links_to_behind} "
          f"(vs {len(snap)} roster->roster; the snapshot keeps "
          f"{len(snap) / (len(snap) + links_to_behind):.1%} of the roster's links to heroes)")
    loners_F = sorted(name(n) for n in nx.isolates(F))
    print(f"alone even in the opened folder: {loners_F}; "
          f"named in plain text on another page: {len(loner_mentions)}")

    # the pages the outsiders gain, for the figure: how many roster pages link to each
    gained = sorted({m for n in outsiders for m in neighbours(F, n) - neighbours(G, n)})
    gained_info = [{"id": m, "name": name(m), "from_roster": from_roster[m],
                    "in_roster": m in roster, "in_giant": m in giant_F} for m in gained]
    links = [{"a": n, "b": m, "out": F.has_edge(n, m), "in": F.has_edge(m, n)}
             for n in outsiders for m in sorted(neighbours(F, n) - neighbours(G, n))]
    filed = info.subcats.str.split(";")
    subcat_size = {c.removeprefix("Category:"): int(filed.apply(lambda f, c=c: c.removeprefix(
        "Category:") in f).sum()) for c in meta["opened_subcats"]}

    # ------------------------------------------------------- why inside / outside?
    info["roster"] = info.index.isin(roster)
    why = info.groupby(["roster", "infobox_hero_marvel", "explicit_parent_tag"]).size()
    print(why)

    data = {
        "snapshot": {"n": G.number_of_nodes(), "m": G.number_of_edges(),
                     "components": len(comps_G), "giant": len(giant_G),
                     "isolates": len(isolates), "island": [name(n) for n in island]},
        "opened": {"n": F.number_of_nodes(), "m": F.number_of_edges(),
                   "behind": len(behind), "components": len(comps_F), "giant": len(giant_F),
                   "isolates": sum(1 for _ in nx.isolates(F)),
                   "subcats": [c.removeprefix("Category:") for c in meta["opened_subcats"]],
                   "all_subcats": [c.removeprefix("Category:") for c in meta["all_subcats"]],
                   "links_roster_to_behind": links_to_behind,
                   "loners": loners_F, "loner_plain_mentions": len(loner_mentions),
                   "latest_text": info.august_timestamp.max()},
        "check_extractor": {"snapshot": len(snap), "ours": len(ours), "both": len(both),
                            "only_snapshot": [list(e) for e in only_snap],
                            "only_ours": [list(e) for e in only_ours]},
        "check_parser": second,
        "outsiders": rows, "gained": gained_info, "links": links,
        "subcat_size": subcat_size,
        "share_kept": round(len(snap) / (len(snap) + links_to_behind), 3),
        "counts": {"teams_dropped": len(meta["team_pages_dropped"]),
                   "renamed_or_merged": len(since),
                   "island_merged": sum(1 for r in rows if r["group"] == "island"
                                        and r["today"] and r["today"]["what"] == "redirected"),
                   "evidence_links": len(evidence),
                   "isolate_pairs": sum(1 for x in links if x["a"] in isolates),
                   "isolate_neighbours": len({x["b"] for x in links if x["a"] in isolates}),
                   "captain_america_isolates": sum(1 for x in links if x["a"] in isolates
                                                   and x["b"] == "Captain_America"),
                   "isolates_still_alone": len(iso_rows) - len(reconnected),
                   "miracleman_family": len(nx.node_connected_component(
                       F.to_undirected(as_view=True), "Miracleman_(character)")),
                   "nick_fury_isolates": sum(1 for x in links if x["a"] in isolates
                                             and x["b"] == "Nick_Fury")},
        "reconnected": len(reconnected), "joined_giant": len(joined),
        "behind_top": [{"name": name(n), "from_roster": from_roster[n], "k_in": kin_F[n],
                        "subcats": info.loc[n, "subcats"]} for n in top_behind],
        "leaderboard": [{"name": name(n), "k_in": kin_F[n], "in_roster": n in roster}
                        for n in board],
        "spiderman": {"k_in_snapshot": G.in_degree(spidey), "k_in_opened": kin_F[spidey],
                      "rank_opened": spidey_rank},
        "since": since.reset_index().to_dict("records"),
        "evidence": evidence.to_dict("records"),
        "meta": meta,
    }
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / "data.json").write_text(json.dumps(data, indent=1, default=str))
    print(f"wrote {DOCS / 'data.json'}")
    check_page(data)


def check_page(data):
    """Check 5: every number typed into the page (marked data-k="path") equals the computed one."""
    page = DOCS / "index.html"
    if not page.exists():
        return
    bad, seen = [], 0
    for path, shown in re.findall(r'data-k="([^"]+)"[^>]*>([^<]+)<', page.read_text()):
        value = data
        for part in path.split("."):
            value = value[int(part)] if isinstance(value, list) else value[part]
        if isinstance(value, float) and value < 1:
            value = f"{value:.0%}"
        seen += 1
        if str(value).replace(",", "") != shown.replace(",", "").strip():
            bad.append((path, shown, value))
    print(f"check 5 page numbers: {seen} checked, {len(bad)} wrong {bad}")
    assert not bad


if __name__ == "__main__":
    main()
