# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Fill the page template with the numbers the analysis scripts wrote.

    uv run scripts/week7/build_page.py

Reads  scripts/week7/page_template.html  and docs/week7/data/{suite,wild,checks}.json
Writes docs/week7/index.html

No number in the prose is typed by hand: every {{ placeholder }} in the template is
computed here from the JSON, and the build stops if one is left unfilled.
"""

import html
import json
import re
from pathlib import Path

from corpus import MIN_WORDS   # the shortest sentence kept, quoted in the prose

HERE = Path(__file__).parent
REPO = HERE.parents[1]
DATA = REPO / "docs" / "week7" / "data"
KEYS = ["labmt", "vader", "distilbert", "roberta"]
SHORT = {"labmt": "LabMT", "vader": "VADER", "distilbert": "DistilBERT", "roberta": "RoBERTa"}
CAT_NAME = {
    "CTRL": "controls", "NEG": "negation", "MIX": "mixed, verdict last", "SARC": "sarcasm",
    "PLOT.stance": "opinion vs plot", "PLOT.narration": "plain plot summary",
    "NAME": "name swap", "WIKI.rank": "Wikipedia praise",
}

esc = html.escape


def pct(x: float, digits: int = 0) -> str:
    return f"{100 * x:.{digits}f}%"


def signed(x: float, digits: int = 2) -> str:
    s = f"{abs(x):.{digits}f}"
    return ("+" if x > 0 else "−" if x < 0 else " ") + s


# ------------------------------------------------------------------ figure data (drawn in the browser by figures.js)
def script_json(obj) -> str:
    """JSON that is safe inside <script type="application/json">: no '</' can close the tag."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def fig1_data(suite: dict) -> dict:
    """Figure 1: pass counts per (attack, instrument), and per cell the sentences behind it."""
    by_id = {it["id"]: it for it in suite["items"]}
    rows = []
    for it in suite["items"]:
        if it["category"] not in suite["categories"]:
            continue    # the NAME.ref rows are references, not tests
        cells = {}
        for k in KEYS:
            # what the instrument had to say: the sealed answer, or for NAME rows its own label on Peter Parker
            want = by_id[it["ref"]][k]["label"] if it["category"] == "NAME" else it["expected"]
            cells[k] = [it[k]["score"], it[k]["label"], it[k]["pass"], want]
        rows.append({"id": it["id"], "cat": it["category"], "text": it["text"], "s": cells})
    return {"keys": KEYS, "short": SHORT, "categories": suite["categories"], "cat_name": CAT_NAME,
            "matrix": suite["matrix"], "totals": suite["attack_totals"], "items": rows}


FIG2_GROUPS = {   # id -> (where it lives in wild.json, label on the page)
    "lead": (("by_section", "lead"), "opening paragraphs"),
    "publication": (("by_section", "publication"), "publication history"),
    "powers": (("by_section", "powers"), "powers & abilities"),
    "plot": (("by_section", "plot"), "plot summary"),
    "media": (("by_section", "media"), "other media"),
    "reception": (("by_section", "reception"), "reception"),
    "plot_fight": (("violence", "with"), "plot, with a fight word"),
    "plot_calm": (("violence", "without"), "plot, no fight word"),
}


def fig2_data(wild: dict) -> dict:
    """Figure 2: label counts per instrument for each group of sentences the buttons can show."""
    groups = {}
    for gid, ((a, b), label) in FIG2_GROUPS.items():
        src = wild[a][b]
        groups[gid] = {"label": label, "n": src[KEYS[0]]["n"],
                       "count": {k: src[k]["count"] for k in KEYS}}
        for k in KEYS:   # every instrument scored the same sentences, and the counts add up
            assert src[k]["n"] == groups[gid]["n"] == sum(src[k]["count"].values())
    return {"keys": KEYS, "short": SHORT, "groups": groups,
            "views": {"pr": ["plot", "reception"], "fight": ["plot_fight", "plot_calm"],
                      "all": ["lead", "publication", "powers", "plot", "media", "reception"]},
            "fight_words": wild["violence"]["words"]}


# ------------------------------------------------------------------ the full attack log (all 68 rows)
def attack_rows(suite: dict) -> str:
    out = []
    for it in suite["items"]:
        cells = []
        for k in KEYS:
            r = it[k]
            mark = "" if "pass" not in r else (" ✓" if r["pass"] else " ✗")
            cls = "num fail" if r.get("pass") is False else "num"
            cells.append(f'<td class="{cls}">{signed(r["score"])} {r["label"]}{mark}</td>')
        want = f"= {it['ref']}" if it["category"] == "NAME" else it["expected"]
        evidence = []
        if it["labmt"]["words"]:
            evidence.append("LabMT: " + ", ".join(f"{w} {h:.2f}" for w, h in it["labmt"]["words"]))
        if it["vader"]["words"]:
            evidence.append("VADER: " + ", ".join(f"{w} {v:+.1f}" for w, v in it["vader"]["words"]))
        ev = f'<br><span class="src">{esc(" · ".join(evidence))}</span>' if evidence else ""
        out.append(
            f'<tr data-cat="{esc(it["category"].replace(".ref", ""))}"><td class="src">{esc(it["id"])}</td>'
            f'<td class="txt">{esc(it["text"])}{ev}</td><td>{esc(want)}</td>{"".join(cells)}</tr>')
    return "\n".join(out)


def score_cells(scores: dict) -> str:
    return "".join(f'<td class="num">{signed(scores[k][0])} {scores[k][1]}</td>' for k in KEYS)


def disagreement_rows(wild: dict) -> str:
    out = []
    for r in wild["top_disagreements"]:
        out.append(f'<tr><td class="txt">{esc(r["text"])}<br><span class="src">'
                   f'{esc(r["page"].replace("_", " "))} · {esc(r["section"])}</span></td>{score_cells(r["scores"])}</tr>')
    return "\n".join(out)


def name_swap_rows(wild: dict) -> str:
    ns = wild["name_swap"]
    out = []
    for k in KEYS:
        ex = ns["examples"][k][0] if ns["examples"][k] else None
        exs = ""
        if ex:
            exs = (f'{esc(ex["text"])}<br><span class="src">{esc(ex["page"].replace("_", " "))}: '
                   f'{signed(ex["before"][0])} {ex["before"][1]} → {signed(ex["after"][0])} {ex["after"][1]} '
                   f'after the swap</span>')
        out.append(f'<tr><th>{SHORT[k]}</th><td class="num">{ns["flips"][k]:,}</td>'
                   f'<td class="num">{pct(ns["flips"][k] / ns["n_sentences_with_name"], 1)}</td>'
                   f'<td class="num">{ns["flips_sam"][k]:,}</td><td class="txt">{exs}</td></tr>')
    return "\n".join(out)


def check_items(checks: dict) -> str:
    out = []
    for c in checks["checks"]:
        tag = '<span class="tag">[ OK ]</span>' if c["ok"] else '<span class="tag xx">[ XX ]</span>'
        note = f' <span class="amber">{esc(c["note"])}</span>' if c["note"] else ""
        out.append(f'<li>{tag} <strong>{esc(c["name"])}</strong> — {esc(c["how"])}.<br>'
                   f'<span class="dim">expected</span> {esc(str(c["expected"]))} '
                   f'<span class="dim">got</span> {esc(str(c["got"]))}{note}</li>')
    return "\n".join(out)


def probe_rows(checks: dict) -> str:
    out = []
    for p in checks["comic_probe"]:
        out.append(f'<tr><td class="txt">{esc(p["text"])}</td><td class="num">{signed(p["distilbert"], 3)}</td>'
                   f'<td class="num">{signed(p["roberta"], 3)}</td></tr>')
    return "\n".join(out)


def assert_claims(items: dict) -> None:
    """Claims the prose makes in words rather than numbers; the build stops if the data disagree."""
    def failed(k, cat):
        return {i for i, it in items.items() if it["category"] == cat and not it[k]["pass"]}
    def passed(k, cat):
        return {i for i, it in items.items() if it["category"] == cat and it[k]["pass"]}
    assert failed("distilbert", "NAME") == {"NA8", "NB8"}, "DistilBERT trips on Abomination only"
    assert failed("roberta", "NAME") == {"NA2", "NB2", "NA8", "NB8"}, "RoBERTa: Happy Sam Sawyer + Abomination"
    assert passed("vader", "NAME") == {"NA8", "NB8"}, "VADER only keeps Abomination stable"
    assert {items[i]["vader"]["label"] for i in ("NA5", "NA6", "NA7", "NB5", "NB6", "NB7")} == {"neg"}
    assert passed("distilbert", "SARC") == {"S4", "S7", "S8"}, "DistilBERT passes S4, S7, S8 on sarcasm"
    assert {items[i]["distilbert"]["label"] for i in ("S2", "S3")} == {"pos"}, "...but calls S2 and S3 positive"
    assert {items[f"NG{i}"]["labmt"]["label"] for i in range(1, 7)} == {"pos"}, "LabMT never tips the sign"


def assert_wild_claims(wild: dict) -> None:
    """Claims the corpus prose makes in words; the build stops if the data no longer support them."""
    top = {r["page"]: r for r in wild["top_disagreements"]}
    lab = lambda page, k: top[page]["scores"][k][1]
    for p in ("Dusk_(comics)", "Hornet_(comics)", "Ricochet_(comics)"):
        assert "murder" in top[p]["text"] and "Identity Crisis" in top[p]["text"]
        assert lab(p, "labmt") == lab(p, "vader") == "neg" and top[p]["scores"]["distilbert"][0] > 0.9
    assert [lab(p, "roberta") for p in ("Dusk_(comics)", "Hornet_(comics)", "Ricochet_(comics)")] == ["neu", "neu", "neg"]
    assert "Civil War" in top["Living_Lightning"]["text"] and lab("Living_Lightning", "labmt") == lab("Living_Lightning", "vader") == "neg"
    wb = top["William_Burnside_(character)"]
    assert wb["section"] == "reception" and "praises" in wb["text"] and wb["scores"]["vader"][0] < -0.9
    assert lab("William_Burnside_(character)", "distilbert") == lab("William_Burnside_(character)", "roberta") == "pos"
    ch = "Charcoal_(comics)"
    assert "failed to provide the contest winner" in top[ch]["text"]
    assert lab(ch, "labmt") == lab(ch, "vader") == "pos" and lab(ch, "distilbert") == lab(ch, "roberta") == "neg"
    # name swap: lexicon flips cannot depend on the placeholder; transformer flips do; VADER flips most
    ns = wild["name_swap"]
    assert all(ns["flips"][k] == ns["flips_sam"][k] for k in ("labmt", "vader"))
    assert ns["flips"]["distilbert"] != ns["flips_sam"]["distilbert"]
    assert max(ns["flips"], key=ns["flips"].get) == "vader"
    assert all(ns["flips"]["vader"] >= 3 * ns["flips"][k] for k in ("labmt", "distilbert", "roberta"))
    ex = lambda k: {e["page"] for e in ns["examples"][k]}
    assert {"Moon_Knight", "War_Machine"} <= ex("labmt") and "Devil_Dinosaur" in ex("vader")
    assert any("Marvel" in e["text"] for e in ns["examples"]["vader"])   # "the publisher's own name"


def main() -> None:
    suite = json.loads((DATA / "suite.json").read_text())
    wild = json.loads((DATA / "wild.json").read_text())
    checks = json.loads((DATA / "checks.json").read_text())
    items = {it["id"]: it for it in suite["items"]}
    assert_claims(items)
    assert_wild_claims(wild)
    # the checks panel explains exactly two failed checks by name
    failed = [c["name"] for c in checks["checks"] if not c["ok"]]
    assert failed == ["Reception sections", "VADER, second implementation"], failed
    note = {c["name"]: c["note"] for c in checks["checks"]}
    assert "Ms. Marvel" in note["Reception sections"]
    assert "differ in their rules" in note["VADER, second implementation"]
    assert "on 0 suite" in note["VADER, second implementation"]   # "Neither touches the attack suite"
    m, tot = suite["matrix"], suite["attack_totals"]

    v = {}   # every value the template may ask for
    v["fig1_json"] = script_json(fig1_data(suite))
    v["attack_rows"] = attack_rows(suite)
    v["fig2_json"] = script_json(fig2_data(wild))
    v["disagreement_rows"] = disagreement_rows(wild)
    v["name_swap_rows"] = name_swap_rows(wild)
    v["check_items"] = check_items(checks)
    v["probe_rows"] = probe_rows(checks)
    v["n_checks"] = len(checks["checks"])
    v["n_top"] = len(wild["top_disagreements"])
    sizes = suite["lexicon_sizes"]
    v["lex_labmt"] = f"{sizes['labmt']:,}"
    v["lex_labmt_kept"] = f"{sizes['labmt_outside_stop_band']:,}"
    v["lex_vader"] = f"{sizes['vader']:,}"
    v["n_checks_ok"] = sum(c["ok"] for c in checks["checks"])

    v["n_items"] = sum(1 for it in suite["items"] if it["category"] != "NAME.ref")
    v["n_items_all"] = len(suite["items"])
    v["n_ctrl"] = m["CTRL"]["labmt"]["n"]
    # attacks scored against the answer "neu" (NAME rows are scored by invariance instead)
    v["n_neu_attacks"] = sum(1 for it in suite["items"]
                             if it["category"] not in ("CTRL", "NAME", "NAME.ref") and it["expected"] == "neu")
    v["min_words"] = MIN_WORDS
    # the blind second labelling and the strict reading of WIKI.rank (run_suite.py)
    bl, wn = suite["blind_second_labelling"], suite["attack_totals_wiki_as_neu"]
    assert len(bl["differ"]) == 2 and all(items[d["id"]]["category"] == "WIKI.rank" for d in bl["differ"]), \
        "prose: 'differed on two, both WIKI.rank'"
    v["blind_agree"] = f"{bl['agree']} of {bl['n']}"
    v["blind_differ"] = "two"
    v["blind_wiki_hes"] = bl["wiki_hesitated_pos_neu"]
    v["blind_wiki_n"] = bl["wiki_n"]
    for k in KEYS:
        v[f"wn_{k}"] = f"{wn[k]['pass']}/{wn[k]['n']}"
    assert wn["distilbert"]["pass"] - wn["roberta"]["pass"] < tot["distilbert"]["pass"] - tot["roberta"]["pass"], "prose: 'the gap shrinks'"
    v["n_attacks"] = tot["labmt"]["n"]
    for k in KEYS:
        v[f"tot_{k}"] = f"{tot[k]['pass']}/{tot[k]['n']}"
        v[f"totpct_{k}"] = pct(tot[k]["pass"] / tot[k]["n"])
        for cat in suite["categories"]:
            v[f"m_{cat}_{k}"] = f"{m[cat][k]['pass']}/{m[cat][k]['n']}"
    sarc = sum(m["SARC"][k]["pass"] for k in KEYS)
    v["sarc_all"] = f"{sarc}/{sum(m['SARC'][k]['n'] for k in KEYS)}"
    for iid in ("C4", "C7", "NG1", "NG5", "M1", "M2", "S1", "PN1", "NA1", "NA2", "NA8"):
        for k in KEYS:
            v[f"{iid}_{k}"] = f"{signed(items[iid][k]['score'])} {items[iid][k]['label']}"
    ng1 = dict(items["NG1"]["labmt"]["words"])
    for w in ("not", "great", "comic"):
        v[f"w_labmt_{w}"] = f"{ng1[w]:.2f}"
    v["w_vader_marvel"] = f"{dict(items['NA1']['vader']['words'])['Marvel']:+.1f}"
    probe = {p["text"]: p for p in checks["comic_probe"]}
    terrible = [t for t in probe if "terrible" in t]
    assert [t for t in terrible if probe[t]["distilbert"] > 0] == ["This is a terrible comic."]
    assert all(probe[t]["roberta"] < 0 for t in terrible) and all(p["distilbert"] > 0 for t, p in probe.items() if "great" in t)
    v["probe_terrible_max"] = signed(max(probe[t]["distilbert"] for t in terrible if t != "This is a terrible comic."), 3)
    v["C4_distilbert_p"] = f"{items['C4']['distilbert']['p']['pos']:.3f}"

    v["n_sentences"] = f"{wild['n_sentences']:,}"
    v["n_plot"] = f"{wild['section_counts']['plot']:,}"
    v["n_reception"] = f"{wild['section_counts']['reception']:,}"
    v["all_four_same"] = pct(wild["all_four_same_label"])
    v["n_split"] = f"{wild['n_split_pos_vs_neg']:,}"
    v["split_pct"] = pct(wild["n_split_pos_vs_neg"] / wild["n_sentences"])
    for k in KEYS:
        for sec in ("plot", "reception"):
            for lab in ("pos", "neu", "neg"):
                v[f"{sec}_{lab}_{k}"] = pct(wild["by_section"][sec][k][lab])
        for lab in ("pos", "neu", "neg"):
            v[f"all_{lab}_{k}"] = pct(wild["overall"][k][lab])
        v[f"viol_neg_{k}"] = pct(wild["violence"]["with"][k]["neg"])
        v[f"calm_neg_{k}"] = pct(wild["violence"]["without"][k]["neg"])
    for k in KEYS:
        v[f"plot_neu_{k}"] = pct(wild["by_section"]["plot"][k]["neu"])
    v["n_violence_words"] = len(wild["violence"]["words"])
    v["viol_share"] = pct(wild["violence"]["share_of_plot_with_violence_word"])
    ag = wild["agreement"]
    v["sign_vader_distilbert"] = pct(ag["distilbert|vader"]["same_sign_when_both_sided"])
    v["sign_labmt_vader"] = pct(ag["labmt|vader"]["same_sign_when_both_sided"])
    v["sign_distilbert_roberta"] = pct(ag["distilbert|roberta"]["same_sign_when_both_sided"])
    ns = wild["name_swap"]
    v["ns_n"] = f"{ns['n_sentences_with_name']:,}"
    v["ns_marvel"] = f"{ns['n_with_word_marvel']:,}"
    for k in KEYS:
        v[f"ns_{k}"] = f"{ns['flips'][k]:,}"
        v[f"nspct_{k}"] = pct(ns["flips"][k] / ns["n_sentences_with_name"], 1)
        v[f"nssam_{k}"] = f"{ns['flips_sam'][k]:,}"
    lead = checks["lead"]
    v["lead_text"] = esc(lead["text"])
    v["n_boiler"] = lead["n_pages_opening_published_by_marvel"]
    v["lead_vader"] = signed(lead["vader_compound"], 2)
    v["lead_labmt"] = f"{signed((lead['labmt_h'] - 5) / 4, 2)} (h = {lead['labmt_h']:.2f})"
    v["lead_labmt_words"] = ", ".join(f"<i>{esc(w)}</i> {h:.2f}" for w, h in lead["labmt_words"])
    v["sample_n"] = f"{len(wild['sample']):,}"

    template = (HERE / "page_template.html").read_text(encoding="utf-8")
    page = re.sub(r"\{\{\s*(\w[\w.]*)\s*\}\}", lambda mo: str(v[mo.group(1)]), template)
    left = re.findall(r"\{\{.*?\}\}", page)
    assert not left, f"unfilled placeholders: {left}"
    (REPO / "docs" / "week7" / "index.html").write_text(page, encoding="utf-8")
    print(f"wrote docs/week7/index.html ({len(page) / 1024:.0f} kB), {len(v)} values available")


if __name__ == "__main__":
    main()
