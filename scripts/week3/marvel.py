"""Shared loader for the week-3 scripts (imported, not run on its own).

The data is the course's frozen week-1 snapshot, tracked in this repo at docs/data/
(byte-identical to the copy on the course data page). Pass another folder as the
environment variable MARVEL_DATA if you want to point the scripts somewhere else.
"""
import json
import os
import re
from pathlib import Path

import networkx as nx
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("MARVEL_DATA", REPO / "docs" / "data"))
OUT = REPO / "docs" / "week3" / "data"

SPIDEY = "Spider-Man"

# Generic Wikipedia disambiguators we drop from station signs ("Hulk", not
# "Hulk (comics)"). Person-specific ones like "(Natasha Romanova)" are kept,
# because they are what tells two characters apart. No two labels collide
# after stripping (checked in journeys.py).
_GENERIC = re.compile(r"\s*\((?:character|characters|comics|Marvel Comics|Marvel)\)$")


def load():
    """Directed graph, exactly as the course data page says: nodes first, then edges.

    Building from the edge list alone would silently drop the 17 isolates.
    """
    nodes = pd.read_csv(DATA / "week1_nodes.tsv", sep="\t", comment="#", quoting=3)
    edges = pd.read_csv(DATA / "week1_edges.tsv", sep="\t", comment="#",
                        names=["source", "target"])
    G = nx.DiGraph()
    G.add_nodes_from(nodes.node_id)
    G.add_edges_from(edges.itertuples(index=False))
    assert (G.number_of_nodes(), G.number_of_edges()) == (303, 1784), G
    names = dict(zip(nodes.node_id, nodes.name))
    return G, names


def label(node_id):
    """Station sign for a page: its title, minus a generic disambiguator.

    We label by page title (node_id), not by the node file's `name` column: for 5 rows
    the two disagree (e.g. Phoenix_Force is named "Phoenix (Guardians of the Galaxy)"),
    and the links point at the node_id's page. journeys.py counts these rows.
    """
    return _GENERIC.sub("", node_id.replace("_", " "))


def giant(G):
    """Undirected giant component.

    Two-way tracks: a link in either direction joins the two pages. A Wikipedia link
    A -> B says the two characters are related; for "does the universe still hang
    together" the direction of the sentence does not matter. A pair linked both ways
    becomes one undirected edge.
    """
    U = G.to_undirected()
    return U.subgraph(max(nx.connected_components(U), key=len)).copy()


def write(name, obj):
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    print(f"wrote {path.relative_to(REPO)} ({path.stat().st_size / 1024:.1f} KB)")
