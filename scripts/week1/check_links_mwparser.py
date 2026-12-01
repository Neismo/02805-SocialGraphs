# /// script
# requires-python = ">=3.12"
# dependencies = ["mwparserfromhell>=0.6", "networkx>=3.4", "pandas>=2.2"]
# ///
"""Second reading of every link: a real wikitext parser instead of our regex.

fetch_fence.py finds [[links]] with a regular expression (wiki.LINK). Here the same August
texts are read with mwparserfromhell, and the resulting edge list is compared with
out/fence_edges.tsv link by link. Same pages, same day, same redirect table -> they should agree.
The first time we ran this it found one link the regex skipped (see wiki.LINK).

Run after fetch_fence.py (it reads the same cached texts; no new downloads if the cache is there):
    uv run scripts/week1/check_links_mwparser.py
Output: out/check_links.json
"""
import json
import re
from pathlib import Path

import mwparserfromhell
import pandas as pd

from fetch_fence import EXPORT_BATCH, SNAPSHOT_END, redirects_to
from wiki import export_as_of, norm

OUT = Path(__file__).resolve().parent / "out"
# not articles (same list as wiki.NOT_ARTICLE)
NOT_ARTICLE = re.compile(
    r"^(file|image|media|category|template|wikipedia|wp|help|portal|special|talk|user|"
    r"draft|module|mos|wikt|wiktionary|commons|species|meta|mw)\s*:", re.IGNORECASE)


def main():
    nodes = pd.read_csv(OUT / "fence_nodes.tsv", sep="\t", keep_default_na=False)
    ours = {tuple(e) for e in pd.read_csv(OUT / "fence_edges.tsv", sep="\t").itertuples(index=False)}
    # the title each page's August text was read under: a renamed roster page under its new
    # title (its history moved with it), everyone else under the node's own title
    renamed = (nodes.in_roster & (nodes.today_title != "") & (nodes.today_title != nodes.title))
    text_title = dict(zip(nodes.node_id, nodes.today_title.where(renamed, nodes.title)))
    want = sorted(set(text_title.values()))
    august = {}
    for k in range(0, len(want), EXPORT_BATCH):
        august.update(export_as_of(want[k:k + EXPORT_BATCH], SNAPSHOT_END))
    # who a title points at: the node's title, a renamed page's new title, or today's redirect
    alias = dict(zip(nodes.title, nodes.node_id))
    alias.update({t: n for n, t in text_title.items()})
    live = dict(zip(nodes.today_title, nodes.node_id))
    live.pop("", None)
    for redirect, target in redirects_to(sorted(live)).items():
        alias.setdefault(redirect, live[target])

    theirs = set()
    for n, t in text_title.items():
        for link in mwparserfromhell.parse(august[t]["text"]).filter_wikilinks(recursive=True):
            title = str(link.title).split("#")[0].strip()
            if not title or NOT_ARTICLE.match(title.lstrip(":")):
                continue
            m = alias.get(norm(title))
            if m is not None and m != n:
                theirs.add((n, m))
    result = {"regex_links": len(ours), "parser_links": len(theirs),
              "only_regex": sorted(ours - theirs), "only_parser": sorted(theirs - ours)}
    (OUT / "check_links.json").write_text(json.dumps(result, indent=1))
    print(result)


if __name__ == "__main__":
    main()
