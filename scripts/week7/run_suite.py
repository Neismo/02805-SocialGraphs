# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "vaderSentiment==3.3.2",
#     "transformers==5.24.1",
#     "torch==2.15.0",
# ]
# ///
"""Run the four sentiment instruments on the pre-registered attack suite.

    uv run scripts/week7/run_suite.py

Reads  scripts/week7/attack_suite.tsv  (committed before any model ever saw it)
       scripts/week7/blind_labels.tsv  (a second, blind labelling of the same sentences, made later)
Writes docs/week7/data/suite.json      (every sentence, every score, the pass/fail matrix)
"""

import csv
import json
from collections import defaultdict
from pathlib import Path

from instruments import (INSTRUMENTS, NAMES, DISTILBERT, ROBERTA, LABMT_URL, STOP_LOW, STOP_HIGH,
                         load_labmt)

HERE = Path(__file__).parent
OUT = HERE.parents[1] / "docs" / "week7" / "data" / "suite.json"

# Order of the rows in the matrix on the page.
CATEGORIES = ["CTRL", "NEG", "MIX", "SARC", "PLOT.stance", "PLOT.narration", "NAME", "WIKI.rank"]


def read_suite() -> list[dict]:
    with open(HERE / "attack_suite.tsv", encoding="utf-8") as f:
        rows = csv.DictReader((l for l in f if not l.startswith("#")), delimiter="\t")
        return list(rows)


def r(x: float) -> float:
    return round(float(x), 3)


def main() -> None:
    items = read_suite()
    texts = [it["text"] for it in items]
    by_id = {it["id"]: it for it in items}

    for key, instrument in INSTRUMENTS.items():
        for it, res in zip(items, instrument(texts)):
            it[key] = res

    # pass / fail. NAME rows: invariance against their reference row; everything else: expected label.
    for it in items:
        if it["category"] == "NAME.ref":
            continue
        for key in INSTRUMENTS:
            want = by_id[it["ref"]][key]["label"] if it["category"] == "NAME" else it["expected"]
            it[key]["pass"] = it[key]["label"] == want

    matrix = {cat: {} for cat in CATEGORIES}
    for cat in CATEGORIES:
        rows = [it for it in items if it["category"] == cat]
        for key in INSTRUMENTS:
            matrix[cat][key] = {"pass": sum(it[key]["pass"] for it in rows), "n": len(rows)}

    attacks = [it for it in items if it["category"] not in ("CTRL", "NAME.ref")]
    totals = {key: {"pass": sum(it[key]["pass"] for it in attacks), "n": len(attacks)}
              for key in INSTRUMENTS}
    # The fairest single number for the two-class model: leave out the rows whose correct answer is neu,
    # which it cannot produce by construction.
    two_class_fair = [it for it in attacks if it["category"] != "PLOT.narration"]
    totals_excl_narration = {key: {"pass": sum(it[key]["pass"] for it in two_class_fair),
                                   "n": len(two_class_fair)} for key in INSTRUMENTS}
    # Sensitivity to the one construct call we are least sure of: WIKI.rank rows report someone
    # else's praise (a poll, an award). Read strictly as "the writer's own stance" they are neu.
    # Same attacks, same model outputs; only the expected label of those 8 rows changes.
    def passes_if_wiki_neu(it, key):
        if it["category"] == "WIKI.rank":
            return it[key]["label"] == "neu"
        return it[key]["pass"]
    totals_wiki_as_neu = {key: {"pass": sum(passes_if_wiki_neu(it, key) for it in attacks), "n": len(attacks)}
                          for key in INSTRUMENTS}

    # A second, blind labelling of the same 68 sentences (blind_labels.tsv, made after the run;
    # see its header for how). Agreement is counted on every row against our expected label.
    with open(HERE / "blind_labels.tsv", encoding="utf-8") as f:
        blind = {r["id"]: r for r in csv.DictReader((l for l in f if not l.startswith("#")), delimiter="\t")}
    assert set(blind) == set(by_id), "blind labels must cover exactly the suite rows"
    differ = [i for i in by_id if blind[i]["label"] != by_id[i]["expected"]]
    wiki_ids = [it["id"] for it in items if it["category"] == "WIKI.rank"]
    blind_summary = {
        "n": len(blind),
        "agree": len(blind) - len(differ),
        "differ": [{"id": i, "ours": by_id[i]["expected"], "blind": blind[i]["label"]} for i in differ],
        "wiki_n": len(wiki_ids),
        "wiki_hesitated_pos_neu": sum({blind[i]["label"], blind[i]["alt"]} == {"pos", "neu"} for i in wiki_ids),
        "hesitated_elsewhere": [i for i in by_id if blind[i]["alt"] and i not in wiki_ids],
    }

    # trim what goes to the page: rounded numbers, matched words, class probabilities
    slim = []
    for it in items:
        row = {k: it[k] for k in ("id", "category", "expected", "ref", "text", "isolates")}
        for key in INSTRUMENTS:
            res = it[key]
            d = {"score": r(res["score"]), "label": res["label"]}
            if "pass" in res:
                d["pass"] = res["pass"]
            if key == "labmt":
                d["h"] = None if res["h"] is None else r(res["h"])
                d["words"] = [[w, h] for w, h in res["words"]]
            if key == "vader":
                d["words"] = [[w, v] for w, v in res["words"]]
            if "p" in res:
                d["p"] = {k: r(v) for k, v in res["p"].items()}
            row[key] = d
        slim.append(row)

    # lexicon sizes, quoted in the instrument table on the page
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
    labmt = load_labmt()
    sizes = {"labmt": len(labmt),
             "labmt_outside_stop_band": sum(not (STOP_LOW < h < STOP_HIGH) for h in labmt.values()),
             "vader": len(SentimentIntensityAnalyzer().lexicon)}

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "instruments": NAMES,
        "models": {"distilbert": list(DISTILBERT), "roberta": list(ROBERTA), "labmt": LABMT_URL},
        "lexicon_sizes": sizes,
        "categories": CATEGORIES,
        "matrix": matrix,
        "attack_totals": totals,
        "attack_totals_excl_narration": totals_excl_narration,
        "attack_totals_wiki_as_neu": totals_wiki_as_neu,
        "blind_second_labelling": blind_summary,
        "items": slim,
    }, indent=1, ensure_ascii=False))

    # console summary, so a run can be checked without opening the JSON
    print(f"{'':16}" + "".join(f"{k:>12}" for k in INSTRUMENTS))
    for cat in CATEGORIES:
        print(f"{cat:16}" + "".join(f"{matrix[cat][k]['pass']:>8}/{matrix[cat][k]['n']:<3}" for k in INSTRUMENTS))
    print(f"{'ALL ATTACKS':16}" + "".join(f"{totals[k]['pass']:>8}/{totals[k]['n']:<3}" for k in INSTRUMENTS))
    print(f"{'excl narration':16}" + "".join(f"{totals_excl_narration[k]['pass']:>8}/{totals_excl_narration[k]['n']:<3}" for k in INSTRUMENTS))
    print(f"{'WIKI.rank = neu':16}" + "".join(f"{totals_wiki_as_neu[k]['pass']:>8}/{totals_wiki_as_neu[k]['n']:<3}" for k in INSTRUMENTS))
    print(f"blind second labelling: {blind_summary['agree']}/{blind_summary['n']} agree; differ {blind_summary['differ']}; "
          f"pos/neu hesitation on {blind_summary['wiki_hesitated_pos_neu']}/{blind_summary['wiki_n']} WIKI.rank rows; "
          f"other hesitations {blind_summary['hesitated_elsewhere']}")
    print()
    for it in items:
        cells = "  ".join(f"{k[:4]}={it[k]['label']}{'' if it[k].get('pass', True) else '!'}{it[k]['score']:+.2f}"
                          for k in INSTRUMENTS)
        print(f"{it['id']:8} {it['expected']:4} {cells}  {it['text']}")


if __name__ == "__main__":
    main()
