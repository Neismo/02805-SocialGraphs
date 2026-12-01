# /// script
# requires-python = ">=3.12"
# dependencies = ["networkx>=3.4", "pandas>=2.2"]
# ///
"""Open the folder the week-1 snapshot left closed -- as it stood on the snapshot date.

The week-1 roster is the 303 pages filed *directly* in Wikipedia's
Category:Marvel Comics superheroes. Wikipedia files many more heroes one level down, in
subcategories such as "Marvel Comics male superheroes". This script:

  1. lists today's subcategories of Category:Marvel Comics superheroes and their member
     articles -- ONE level down, no deeper (see opens_subcat below);
  2. downloads the wiki-source of the roster pages and of those members AS IT STOOD AT THE
     END OF THE SNAPSHOT DAY (2026-08-26), so our network and the course's are cut at the
     same moment;
  3. extracts the [[internal links]] written in each article's own wiki-source (navbox
     templates are not expanded -- the snapshot was built the same way);
  4. resolves redirects and keeps only links between pages of the opened folder;
  5. records what has happened since August to roster pages that are now redirects.

Outputs (small, committed), in scripts/week1/out/:
  fence_nodes.tsv   one row per page of the opened folder
  fence_edges.tsv   directed links between them (August text)
  evidence.tsv      the wiki-source around every link that touches a page outside the
                    snapshot's giant component -- so each one can be checked by eye
  since.tsv         roster pages that are redirects today: where to, and since when
  fence_meta.json   category facts and counts
Raw responses are cached in scripts/week1/cache/ (git-ignored).

Run:  uv run scripts/week1/fetch_fence.py   (a few minutes the first time; re-runs use the cache)
"""
import json
import re
from pathlib import Path

import networkx as nx
import pandas as pd

from wiki import api, export_as_of, link_snippet, linked_titles, norm

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
OUT = HERE / "out"

PARENT = "Category:Marvel Comics superheroes"
# The course README: "snapshot 2026-08-26". We take every page as it stood at the END of
# that day (UTC). An edit made on the 26th after the crawl would slip in; the edge-by-edge
# comparison with the snapshot (analyze_fence.py) is where that would show up.
SNAPSHOT_END = "2026-08-26T23:59:59Z"
EXPORT_BATCH = 50    # pages per Special:Export call (keeps each response a few MB)


def opens_subcat(title):
    """Which subcategories count as 'more heroes, filed one level down'.

    Keep the ones that sort characters by an attribute -- male, female, American, child,
    extraterrestrial, LGBTQ, '...who debuted as supervillains'. Drop 'superhero teams' (a team
    page is not a character) and topic categories such as 'Captain Britain' or
    'Hawkeye (comics)' (they also hold comic-book titles and other non-character pages).
    """
    return "superheroes" in title and "teams" not in title


def category_members(category, cmtype):
    """All members of one category ('page' or 'subcat'), following continuation."""
    members, cont = [], {}
    while True:
        data = api(action="query", list="categorymembers", cmtitle=category,
                   cmtype=cmtype, cmlimit="max", **cont)
        members += [m["title"] for m in data["query"]["categorymembers"]]
        if "continue" not in data:
            return members
        cont = {"cmcontinue": data["continue"]["cmcontinue"]}


def canonical_titles(titles):
    """Map each title to the article it lands on TODAY (normalisation + redirect)."""
    mapping = {}
    for i in range(0, len(titles), 50):                     # the API takes 50 titles a call
        batch = titles[i:i + 50]
        data = api(action="query", titles="|".join(batch), redirects="1")
        hops = {h["from"]: h["to"] for key in ("normalized", "redirects")
                for h in data["query"].get(key, [])}
        for t in batch:
            cur = t
            while cur in hops and hops[cur] != cur:         # normalised, then redirected
                cur = hops[cur]
            mapping[t] = cur
    return mapping


def redirects_to(titles):
    """Every redirect (article namespace) that points at one of these articles today."""
    found = {}
    for i in range(0, len(titles), 50):
        batch, cont = titles[i:i + 50], {}
        while True:
            data = api(action="query", prop="redirects", titles="|".join(batch),
                       rdnamespace="0", rdlimit="max", **cont)
            for page in data["query"]["pages"]:
                for rd in page.get("redirects", []):
                    found[rd["title"]] = page["title"]
            if "continue" not in data:
                break
            cont = {k: v for k, v in data["continue"].items() if k != "continue"}
    return found


def became_redirect(title):
    """Timestamp of the first edit after the snapshot that left the page redirect-sized.

    A redirect page is a single line (well under 300 bytes); a character article is
    kilobytes. We only ask for sizes and dates -- no editor names are fetched or stored.
    """
    data = api(action="query", prop="revisions", titles=title, rvdir="newer",
               rvstart=SNAPSHOT_END, rvlimit="50", rvprop="timestamp|size")
    for rev in data["query"]["pages"][0].get("revisions", []):
        if rev["size"] < 300:
            return rev["timestamp"]
    return None


def moved_after(title, when):
    """If `title` was moved (renamed) after `when`, the title it ends up at, and the date.

    Follows a chain of moves. Uses the public move log -- titles and dates only.
    """
    final, first_date = None, None
    current, t0 = title, when
    for _ in range(5):                                      # a chain longer than 5 is absurd
        data = api(action="query", list="logevents", letype="move", letitle=current,
                   ledir="newer", lestart=t0, lelimit="10", leprop="title|timestamp|details")
        moves = data["query"]["logevents"]
        if not moves:
            break
        current, t0 = moves[0]["params"]["target_title"], moves[0]["timestamp"]
        final, first_date = current, first_date or moves[0]["timestamp"][:10]
    return final, first_date


# The page's FIRST infobox says what the page is about (a character page may embed a second,
# team infobox further down -- that does not make it a team page).
FIRST_INFOBOX = re.compile(r"\{\{\s*(Infobox[^|\n}<]*)", re.I)


def is_team_page(text):
    first = FIRST_INFOBOX.search(text)
    return bool(first) and re.match(r"infobox comics (organization|team)", first.group(1).strip(), re.I) is not None


def is_redirect(text):
    return bool(re.match(r"\s*#redirect", text, re.I))


# Facts that say *why* a page is (or isn't) filed directly in the parent category.
# {{Infobox comics character}} files a page into "Marvel Comics superheroes" behind the
# scenes when it has  | hero = y  and  | subcat = Marvel Comics ; other pages carry an
# explicit [[Category:...]] tag. We record both.
EXPLICIT_CAT = re.compile(r"\[\[\s*Category\s*:\s*Marvel Comics superheroes\s*[|\]]", re.I)
INFOBOX_HERO = re.compile(r"^\s*\|\s*hero\s*=\s*y", re.I | re.M)
INFOBOX_SUBCAT = re.compile(r"^\s*\|\s*subcat\s*=\s*Marvel Comics\s*$", re.I | re.M)
# The infobox's first-appearance field, and the first plausible year written in it.
DEBUT_FIELD = re.compile(r"^\s*\|\s*(?:debut|first|first_appearance)\s*=(.*)$", re.I | re.M)
YEAR = re.compile(r"\b(19[3-9]\d|20[0-2]\d)\b")


def debut_year(wikitext):
    for field in DEBUT_FIELD.findall(re.sub(r"<!--.*?-->", "", wikitext, flags=re.S)):
        year = YEAR.search(field)
        if year:
            return int(year.group(1))
    return None


def main():
    OUT.mkdir(exist_ok=True)
    roster_nodes = pd.read_csv(REPO / "docs/data/week1_nodes.tsv", sep="\t", comment="#",
                               quoting=3)
    snap_edges = pd.read_csv(REPO / "docs/data/week1_edges.tsv", sep="\t", comment="#",
                             names=["source", "target"])
    roster_ids = roster_nodes.node_id.tolist()
    print(f"roster: {len(roster_ids)} pages")

    # 1. The folder today: its direct pages (to measure drift) and its subfolders.
    direct_now = category_members(PARENT, "page")
    subcats = category_members(PARENT, "subcat")
    opened = [c for c in subcats if opens_subcat(c)]
    print(f"{PARENT}: {len(direct_now)} direct pages today, {len(subcats)} subcategories")
    print(f"opening {len(opened)}: {[c.removeprefix('Category:') for c in opened]}")
    membership = {}                                     # member title -> opened subcats
    for cat in opened:
        for title in category_members(cat, "page"):
            membership.setdefault(title, set()).add(cat.removeprefix("Category:"))

    # 2. Who is who.
    #    * A subfolder entry that is only a REDIRECT (a character without an article of its
    #      own, usually pointing into a "List of Marvel Comics characters" page) is not a
    #      page of the network -- the roster has no list pages either. We drop those.
    #    * A roster page keeps its snapshot title. If it is no longer an article today, the
    #      move log tells us whether it was RENAMED (moved: same article, new title) or
    #      MERGED (turned into a redirect where it stands).
    #    * A subfolder article that is a renamed roster page is that roster node, not a new one.
    roster_title = {i: norm(i) for i in roster_ids}
    canon = canonical_titles(sorted(set(roster_title.values()) | set(membership) | set(direct_now)))
    redirect_entries = sorted(t for t in membership if canon[t] != t)
    members = {t: cats for t, cats in membership.items() if canon[t] == t}
    print(f"subfolder entries: {len(membership)}; {len(redirect_entries)} are redirects "
          f"(no article of their own) and are dropped")
    today_of, since = {}, []
    for i, t in roster_title.items():
        if canon[t] == t:
            today_of[i] = t                                 # still an article, same title
            continue
        new_title, when = moved_after(t, SNAPSHOT_END)
        if new_title:                                       # renamed: follow the move
            today_of[i] = new_title
            since.append({"node_id": i, "what": "renamed", "to": new_title, "on": when})
        else:                                               # redirected where it stands (merged)
            since.append({"node_id": i, "what": "redirected", "to": canon[t],
                          "on": (became_redirect(t) or "")[:10]})
    same_as_roster = {today: i for i, today in today_of.items()
                      if today != roster_title[i] and today in members}
    roster_today = set(today_of.values())
    extra = sorted(t for t in members if t not in roster_today)   # behind the fence
    print(f"subfolder articles: {len(members)}, of which {len(extra)} are not roster pages")

    # 3. August text: roster pages under their snapshot titles (a renamed page under its new
    #    title -- its history moved with it), the rest under today's titles.
    text_title = {i: (today_of[i] if any(r["node_id"] == i and r["what"] == "renamed"
                                         for r in since) else roster_title[i])
                  for i in roster_ids}
    want = sorted(set(text_title.values()) | set(extra))
    august = {}
    for k in range(0, len(want), EXPORT_BATCH):
        august.update(export_as_of(want[k:k + EXPORT_BATCH], SNAPSHOT_END))
        print(f"  August text: {min(k + EXPORT_BATCH, len(want))}/{len(want)}", flush=True)
    missing_roster = [i for i, t in text_title.items()
                      if t not in august or is_redirect(august[t]["text"])]
    assert not missing_roster, f"no August article for roster pages {missing_roster}"
    not_yet = [t for t in extra if t not in august or is_redirect(august[t]["text"])]
    extra = [t for t in extra if t not in not_yet]
    print(f"subfolder articles that were not yet an article on the snapshot date: {len(not_yet)}")
    # Teams filed among the heroes (Avengers, X-Men, ... sit in "American superheroes"). Teams
    # have their own subfolder, which we did not open, so we drop them here too. The roster
    # is left exactly as the course froze it.
    teams = sorted(t for t in extra if is_team_page(august[t]["text"]))
    extra = [t for t in extra if t not in teams]
    print(f"team pages dropped: {teams}")

    # node ids: roster pages keep the snapshot's id, everyone else the same underscore form
    node_title = {i: roster_title[i] for i in roster_ids}
    node_title.update({t.replace(" ", "_"): t for t in extra})
    text_title.update({t.replace(" ", "_"): t for t in extra})
    # 4. Resolve link targets. A title points at a node if it IS the node's title, or is a
    #    redirect (today) to a page that is still that node's article today.
    roster = set(roster_ids)
    alias = {t: n for n, t in node_title.items()}
    alias.update({today: i for i, today in today_of.items()})     # renamed pages, new title
    # the title each node lives under today; merged roster pages have none (their redirects
    # now lead into a list or team page, which is not the character)
    live = {n: (today_of.get(n) if n in roster else t) for n, t in node_title.items()}
    live = {n: t for n, t in live.items() if t}
    for redirect, target in redirects_to(sorted(set(live.values()))).items():
        owner = alias.get(target)
        if owner is not None and redirect not in alias:
            alias[redirect] = owner
    edges = set()
    for n, t in node_title.items():
        for target in linked_titles(august[text_title[n]]["text"]):
            m = alias.get(target)
            if m is not None and m != n:                 # simple graph: no self-links
                edges.add((n, m))
    print(f"links inside the opened folder (August text): {len(edges)}")

    rows = []
    for n, t in node_title.items():
        text = august[text_title[n]]["text"]
        rows.append({
            "node_id": n, "title": t,
            "in_roster": n in roster,
            "subcats": ";".join(sorted(members.get(live.get(n, ""), []))),
            "today_title": live.get(n, ""),                # empty = merged away since August
            "explicit_parent_tag": bool(EXPLICIT_CAT.search(text)),
            "infobox_hero_marvel": bool(INFOBOX_HERO.search(text) and INFOBOX_SUBCAT.search(text)),
            "debut_year": debut_year(text),
            "wikitext_chars": len(text),
            "august_revid": august[text_title[n]]["revid"],
            "august_timestamp": august[text_title[n]]["timestamp"],
        })
    pd.DataFrame(rows).sort_values("node_id").to_csv(OUT / "fence_nodes.tsv", sep="\t", index=False)
    pd.DataFrame(sorted(edges), columns=["source", "target"]).to_csv(
        OUT / "fence_edges.tsv", sep="\t", index=False)

    # 5. Evidence: the August wiki-source behind every link that touches a page outside the
    #    snapshot's giant component (the isolates and the island).
    G = nx.DiGraph()
    G.add_nodes_from(roster_ids)
    G.add_edges_from(snap_edges.itertuples(index=False))
    giant = max(nx.weakly_connected_components(G), key=len)
    outsiders = set(roster_ids) - giant
    names_of = {}
    for t, n in alias.items():
        names_of.setdefault(n, set()).add(t)
    evidence = []
    for s, t in sorted(edges):
        if s in outsiders or t in outsiders:
            snippet, written = link_snippet(august[text_title[s]]["text"], names_of[t])
            evidence.append({"source": s, "target": t, "snippet": snippet,
                             # a link written as a redirect, e.g. [[Carter Slade]] -> Phantom Rider
                             "via": "" if written == node_title[t] else written})
    pd.DataFrame(evidence).to_csv(OUT / "evidence.tsv", sep="\t", index=False)

    # 5b. Second look at the pages that stay alone even in the opened folder: does any other
    #     page NAME them in plain text without linking? (A miss in our link reading would
    #     show up here.) Name = title without the "(comics)"-style suffix, case-sensitive.
    linked = {n for e in edges for n in e}
    loners = sorted(n for n in node_title if n not in linked)
    mentions = []
    for n in loners:
        word = re.sub(r"\s*\(.*\)$", "", node_title[n])
        for m, t in node_title.items():
            text = august[text_title[m]]["text"]
            if m != n and re.search(rf"\b{re.escape(word)}\b", text):
                i = re.search(rf"\b{re.escape(word)}\b", text).start()
                mentions.append({"loner": n, "name": word, "page": m,
                                 "snippet": " ".join(text[max(0, i - 90):i + 90].split())})
    pd.DataFrame(mentions, columns=["loner", "name", "page", "snippet"]).to_csv(
        OUT / "loner_mentions.tsv", sep="\t", index=False)
    print(f"pages that stay alone: {loners}; plain-text mentions elsewhere: {len(mentions)}")

    # 5c. The parent folder today vs the roster. Today's parent lists pages the roster lacks.
    #     Did they join after August, or were they already filed there? We cannot list the
    #     category as it was, but we can read each entry's August text for an explicit
    #     [[Category:Marvel Comics superheroes]] tag. A redirect entry stands for the page it
    #     points to (the course's roster resolves redirects the same way).
    parent_extra = sorted(set(canon[t] for t in direct_now) - roster_today)
    extra_entries = sorted(t for t in direct_now if canon[t] in parent_extra)
    entry_text = {}
    for k in range(0, len(extra_entries), EXPORT_BATCH):
        entry_text.update(export_as_of(extra_entries[k:k + EXPORT_BATCH], SNAPSHOT_END))
    tagged_in_august = sorted({canon[t] for t in extra_entries
                               if t in entry_text and EXPLICIT_CAT.search(entry_text[t]["text"])})
    via_redirect_only = sorted(set(parent_extra) - set(direct_now))
    # article pages filed straight in the parent that are in neither network (e.g. Red Hulk):
    # does any of them link to an isolate or the island page? (by title or today's redirect)
    outside_both = sorted(p for p in parent_extra if p in direct_now and p not in alias)
    outside_links = sorted({(p, alias[t]) for p in outside_both if p in entry_text
                            for t in linked_titles(entry_text[p]["text"])
                            if alias.get(t) in outsiders})
    print(f"parent today: {len(parent_extra)} pages not in the roster; {len(tagged_in_august)} were "
          f"tagged into it in August already; {len(via_redirect_only)} only through redirects; "
          f"{len(outside_both)} articles in neither network, links from them to outsiders: {outside_links}")

    # 6. Since August: roster pages that are no longer articles under their snapshot title.
    pd.DataFrame(since).to_csv(OUT / "since.tsv", sep="\t", index=False)
    print(f"roster pages renamed or merged since the snapshot: {len(since)}")

    meta = {"parent": PARENT, "snapshot_end": SNAPSHOT_END,
            "all_subcats": subcats, "opened_subcats": opened,
            "direct_pages_today": len(direct_now),
            "parent_pages_not_in_roster": len(parent_extra),
            "parent_pages_not_in_roster_tagged_in_august": len(tagged_in_august),
            "parent_pages_not_in_roster_via_redirect_only": len(via_redirect_only),
            "parent_articles_in_neither_network": outside_both,
            "links_from_those_to_outsiders": [list(e) for e in outside_links],
            "parent_pages_not_in_roster_untagged_in_august": sorted(set(parent_extra) - set(tagged_in_august)),
            "subfolder_entries": len(membership),
            "subfolder_redirect_entries": len(redirect_entries),
            "subfolder_articles": len(members),
            "subfolder_articles_not_in_roster": len(extra) + len(not_yet) + len(teams),
            "behind_the_fence": len(extra),
            "not_yet_an_article_in_august": len(not_yet),
            "team_pages_dropped": teams,
            "same_article_as_roster_page": same_as_roster}
    (OUT / "fence_meta.json").write_text(json.dumps(meta, indent=1))
    print(f"wrote {sorted(p.name for p in OUT.iterdir())}")


if __name__ == "__main__":
    main()
