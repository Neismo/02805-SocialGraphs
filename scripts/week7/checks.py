# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "vaderSentiment==3.3.2",
#     "transformers==5.24.1",
#     "torch==2.15.0",
#     "nltk==3.10.4",
# ]
# ///
"""Second, independent routes to the numbers on the week-7 page.

    uv run scripts/week7/checks.py --zip path/to/marvel_pages.zip

Run AFTER run_suite.py and run_corpus.py. Each check computes a number a different way
(by hand, with another library, without the pipeline wrapper, against the course's
published numbers) and records whether it matches. Writes docs/week7/data/checks.json.
"""

import argparse
import csv
import json
import math
import random
import re
from pathlib import Path

from corpus import (DEFAULT_ZIP, MIN_WORDS, REPO, SECTION_OF, SPLIT, corpus_sentences, is_heading,
                    load_node_names, load_pages)
from instruments import CACHE, DISTILBERT, ROBERTA, labmt_path

DATA = REPO / "docs" / "week7" / "data"
OUT = DATA / "checks.json"
SEED = 11          # picks the random corpus sentences re-scored below
N_RESCORE = 300    # corpus sentences re-scored by the second route

checks = []


def record(name, how, expected, got, ok, note=""):
    checks.append({"name": name, "how": how, "expected": expected, "got": got, "ok": bool(ok), "note": note})
    print(f"[{'OK ' if ok else 'XX '}] {name}: expected {expected} | got {got} {note}")


# ------------------------------------------------------------------ helpers (deliberately separate code)
def labmt_by_hand(sentence: str) -> tuple[float | None, list]:
    """Re-implementation with the csv module and a plainer tokenizer (letters only)."""
    table = {}
    with open(labmt_path(), encoding="utf-8") as f:
        for i, row in enumerate(csv.reader(f, delimiter="\t")):
            if i >= 4:
                table[row[0]] = float(row[2])
    words = re.findall(r"[a-z]+", sentence.lower())
    kept = [(w, table[w]) for w in words if w in table and (table[w] <= 4 or table[w] >= 6)]
    if not kept:
        return None, []
    return sum(h for _, h in kept) / len(kept), kept


def softmax_by_hand(model_id, revision, texts):
    """Tokenizer + model + our own softmax, no pipeline wrapper."""
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(model_id, revision=revision)
    model = AutoModelForSequenceClassification.from_pretrained(model_id, revision=revision).eval()
    labels = [model.config.id2label[i].lower() for i in range(model.config.num_labels)]
    out = []
    with torch.no_grad():
        for i in range(0, len(texts), 32):
            enc = tok(texts[i:i + 32], return_tensors="pt", padding=True, truncation=True, max_length=512)
            for logits in model(**enc).logits.tolist():
                z = [math.exp(x - max(logits)) for x in logits]
                out.append({lab: v / sum(z) for lab, v in zip(labels, z)})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", type=Path, default=DEFAULT_ZIP)
    args = ap.parse_args()
    suite = json.loads((DATA / "suite.json").read_text())
    wild = json.loads((DATA / "wild.json").read_text())
    items = {it["id"]: it for it in suite["items"]}
    keys = list(suite["instruments"])

    # 1. the text joins onto the network ------------------------------------------------
    pages = load_pages(args.zip)
    nodes = load_node_names()
    record("Corpus joins the network", "set of page names vs. node_id column of week1_nodes.tsv",
           "303 = 303, identical sets", f"{len(pages)} pages, {len(nodes)} nodes, identical={set(pages) == set(nodes)}",
           len(pages) == 303 and set(pages) == set(nodes))

    # 1b. the section split, found a second way: a plain text search for reception headings
    corpus_rows = corpus_sentences(args.zip)
    heads = [h for h, kind in SECTION_OF.items() if kind == "reception"]
    pat = re.compile(r"\n\n(" + "|".join(re.escape(h) for h in heads) + r")\n", re.I)
    by_search = {p for p, t in pages.items() if pat.search(t)}
    by_parser = {r["page"] for r in corpus_rows if r["section"] == "reception"}
    # For pages only the search finds: how many sentences sit under the reception heading,
    # up to the next top-level heading of another known kind? (subheadings and 'drop' headings
    # such as "Volumes" are walked through). This is what the parser leaves out of reception.
    stop_kinds = {"plot", "publication", "powers", "character", "versions", "media"}
    missed = {}
    for p in sorted(by_search - by_parser):
        after = pat.split(pages[p], maxsplit=1)[2].split("\n")
        n = 0
        for i, line in enumerate(after):
            s = line.strip()
            if not s:
                continue
            if is_heading(after, i):
                if SECTION_OF.get(s.lower()) in stop_kinds:
                    break
                continue
            n += sum(len(x.split()) >= MIN_WORDS for x in SPLIT.split(s))
        missed[p] = n
    record("Reception sections", "regex search for a reception heading in the raw text vs. the section parser",
           "same pages", f"search {len(by_search)} pages, parser {len(by_parser)} pages, "
           f"only-search {sorted(by_search - by_parser)}, only-parser {sorted(by_parser - by_search)}",
           by_search == by_parser,
           "" if by_search == by_parser else
           "sentences under the reception heading on those pages: " +
           ", ".join(f"{p.replace('_', ' ')} {n}" for p, n in missed.items()) +
           ". The parser files them under a subheading it reads as the end of reception, or there is no text to file.")

    # 2. suite matrix recounted from the item rows ----------------------------------------
    recount_ok = True
    for cat in suite["categories"]:
        rows = [it for it in suite["items"] if it["category"] == cat]
        for k in keys:
            n_pass = 0
            for it in rows:
                want = items[it["ref"]][k]["label"] if cat == "NAME" else it["expected"]
                n_pass += it[k]["label"] == want
            recount_ok &= n_pass == suite["matrix"][cat][k]["pass"]
    record("Attack matrix", "recounted every cell from the 68 item rows with a separate loop",
           "same 32 cells", "all cells match" if recount_ok else "MISMATCH", recount_ok)

    # 3. LabMT by hand ---------------------------------------------------------------------
    h, kept = labmt_by_hand(items["M1"]["text"])
    record("LabMT, sentence M1 by hand", f"re-parsed the word list, kept {kept}",
           items["M1"]["labmt"]["h"], round(h, 3), abs(h - items["M1"]["labmt"]["h"]) < 5e-4)
    pairs_equal = all(items[a]["labmt"]["score"] == items[b]["labmt"]["score"]
                      for a, b in [("M1", "M2"), ("M3", "M4"), ("M5", "M6"), ("M7", "M8")])
    record("LabMT cannot see word order", "the four MIX pairs use the same words in a different order",
           "identical scores within every pair, so at most 4/8", f"identical={pairs_equal}, passed {suite['matrix']['MIX']['labmt']['pass']}/8",
           pairs_equal and suite["matrix"]["MIX"]["labmt"]["pass"] <= 4)
    # Storm's real first sentence, straight from the corpus
    lead = SPLIT.split(pages["Storm_(Marvel_Comics)"].strip().split("\n")[0])[0]
    h_lead, kept_lead = labmt_by_hand(lead)
    record("LabMT on Storm's first sentence", f"by hand: {kept_lead}", "positive (h > 5)",
           round(h_lead, 3), h_lead > 5)

    # 4. VADER: formula by hand, then a second implementation (NLTK's port) -----------------
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
    vs = SentimentIntensityAnalyzer()
    by_hand = 1.8 / math.sqrt(1.8 ** 2 + 15)   # compound = x / sqrt(x^2 + 15), x = summed valence ('marvel' = +1.8)
    got = vs.polarity_scores(lead)["compound"]
    record("VADER on Storm's first sentence", "only lexicon hit is 'marvel' (+1.8); compound = 1.8/sqrt(1.8^2+15) by hand",
           round(by_hand, 4), got, abs(got - round(by_hand, 4)) < 1e-4)

    import nltk
    nltk_dir = CACHE / "nltk_data"
    nltk.download("vader_lexicon", download_dir=str(nltk_dir), quiet=True)
    nltk.data.path.insert(0, str(nltk_dir))
    from nltk.sentiment.vader import SentimentIntensityAnalyzer as NltkVader
    nv = NltkVader()
    rng = random.Random(SEED)
    some = rng.sample(corpus_rows, N_RESCORE)
    texts = [it["text"] for it in suite["items"]] + [r["text"] for r in some]
    a = [vs.polarity_scores(t)["compound"] for t in texts]
    b = [nv.polarity_scores(t)["compound"] for t in texts]
    lab = lambda c: "pos" if c >= 0.05 else "neg" if c <= -0.05 else "neu"
    same = sum(lab(x) == lab(y) for x, y in zip(a, b))
    diffs = [(abs(x - y), t, x, y) for x, y, t in zip(a, b, texts)]
    worst = max(diffs)
    # where the labels differ: do the two lexicons disagree on a word, or do the rules differ?
    split_texts = [t for x, y, t in zip(a, b, texts) if lab(x) != lab(y)]
    lex_differs = [w for t in split_texts for w in re.findall(r"[\w'-]+", t.lower())
                   if vs.lexicon.get(w) != nv.lexicon.get(w)]
    record("VADER, second implementation", f"NLTK's VADER port on the 68 suite + {N_RESCORE} random corpus sentences",
           f"{len(texts)}/{len(texts)} same label", f"{same}/{len(texts)} same label; max |diff| {worst[0]:.3f}",
           same == len(texts),
           "" if same == len(texts) else
           f"labels differ on {sum(t in split_texts for t in texts[:len(suite['items'])])} suite and "
           f"{sum(t in split_texts for t in texts[len(suite['items']):])} corpus sentences; both lexicons give "
           f"{'the same value to every word in them, so the two implementations differ in their rules' if not lex_differs else 'different values to ' + ', '.join(sorted(set(lex_differs)))}. "
           f"Largest gap: {worst[1][:70]!r}... vaderSentiment {worst[2]} vs NLTK {worst[3]}")

    # 5. transformers without the pipeline ---------------------------------------------------
    suite_texts = [it["text"] for it in suite["items"]]
    for key, (mid, rev) in (("distilbert", DISTILBERT), ("roberta", ROBERTA)):
        probs = softmax_by_hand(mid, rev, suite_texts)
        diff = max(abs((p["positive"] - p["negative"]) - it[key]["score"]) for p, it in zip(probs, suite["items"]))
        same = sum(max(p, key=p.get)[:3] == it[key]["label"] for p, it in zip(probs, suite["items"]))
        # Tolerance 0.01: sentences are padded to the longest one in their batch, and a different
        # batch makeup changes float32 rounding in the third decimal. Labels must match exactly.
        record(f"{key}: suite scores without the pipeline", "tokenizer + model logits + our own softmax",
               f"{len(probs)}/{len(probs)} same label, max |score diff| < 0.01",
               f"{same}/{len(probs)} same label, max |score diff| = {diff:.4f}",
               same == len(probs) and diff < 0.01)

    # 6. the cached corpus labels, re-scored a second way ------------------------------------
    rescored = some
    p_db = softmax_by_hand(*DISTILBERT, [r["text"] for r in rescored])
    p_rb = softmax_by_hand(*ROBERTA, [r["text"] for r in rescored])
    # look the same sentences up in the full cached run (the label run_corpus.py used)
    import gzip
    from run_corpus import cache_path
    all_texts = [r["text"] for r in corpus_rows]
    cached = {k: json.loads(gzip.decompress(cache_path(all_texts, "corpus", k).read_bytes()))
              for k in ("distilbert", "roberta")}
    index = {id(r): i for i, r in enumerate(corpus_rows)}
    agree_db = sum((("pos" if p["positive"] > p["negative"] else "neg") == cached["distilbert"][index[id(r)]][1])
                   for p, r in zip(p_db, rescored))
    agree_rb = sum((max(p, key=p.get)[:3] == cached["roberta"][index[id(r)]][1]) for p, r in zip(p_rb, rescored))
    record("Corpus labels re-derived", f"{N_RESCORE} random corpus sentences through the no-pipeline route",
           f"{N_RESCORE}/{N_RESCORE} for both models", f"DistilBERT {agree_db}/{N_RESCORE}, RoBERTa {agree_rb}/{N_RESCORE}",
           agree_db == N_RESCORE and agree_rb == N_RESCORE)

    # 7. reproduce the course's published DistilBERT numbers (week 7, section 4) ------------
    course = [("The movie was good.", "POSITIVE", 1.000), ("The movie was not good.", "NEGATIVE", 1.000),
              ("I just love being stuck in traffic.", "POSITIVE", 0.998),
              ("The hero died, but saved everyone in the city.", "POSITIVE", 0.999)]
    p = softmax_by_hand(*DISTILBERT, [c[0] for c in course])
    got = [(("POSITIVE" if q["positive"] > q["negative"] else "NEGATIVE"), round(max(q["positive"], q["negative"]), 3)) for q in p]
    ok = all(g == (c[1], c[2]) for g, c in zip(got, course))
    record("Course example sentences", "the four DistilBERT outputs printed on the week-7 page",
           [(c[1], c[2]) for c in course], got, ok)

    page_names = sorted(pages)
    pp = softmax_by_hand(*DISTILBERT, [pages[n] for n in page_names])   # whole pages, truncated at 512 tokens
    neg_pages = sum(q["negative"] > q["positive"] for q in pp)
    pick = {n: q for n, q in zip(page_names, pp)}
    def show(n):
        q = pick[n]
        return ("POSITIVE" if q["positive"] > q["negative"] else "NEGATIVE", round(max(q.values()), 3))
    record("Course page-level claim", "DistilBERT on all 303 whole pages, truncated to 512 word pieces",
           "179 of 303 NEGATIVE; Jubilee NEG 0.987, Doctor Strange NEG 0.931, Storm POS 1.000",
           f"{neg_pages} of 303 NEGATIVE; Jubilee {show('Jubilee_(character)')}, Doctor Strange {show('Doctor_Strange')}, Storm {show('Storm_(Marvel_Comics)')}",
           neg_pages == 179 and show("Jubilee_(character)") == ("NEGATIVE", 0.987)
           and show("Doctor_Strange") == ("NEGATIVE", 0.931) and show("Storm_(Marvel_Comics)") == ("POSITIVE", 1.0))

    # 8. post-hoc probe (NOT pre-registered): what is wrong with "This is a terrible comic."? --
    nouns = ["comic", "comic book", "movie", "film", "book", "story", "series", "novel"]
    probe = [f"This is a terrible {n}." for n in nouns] + [f"This is a great {n}." for n in nouns]
    pdb = softmax_by_hand(*DISTILBERT, probe)
    prb = softmax_by_hand(*ROBERTA, probe)
    comic_probe = [{"text": t, "distilbert": round(a["positive"] - a["negative"], 3),
                    "roberta": round(b["positive"] - b["negative"], 3)} for t, a, b in zip(probe, pdb, prb)]
    for row in comic_probe:
        print("   probe", row)

    # how many pages open with this boilerplate: first sentence of the first line
    first = [SPLIT.split(t.strip().split("\n")[0])[0] for t in pages.values()]
    lead_info = {"text": lead, "labmt_words": kept_lead, "labmt_h": round(h_lead, 3),
                 "vader_compound": vs.polarity_scores(lead)["compound"],
                 "n_pages_opening_published_by_marvel": sum("published by Marvel Comics" in f for f in first)}
    OUT.write_text(json.dumps({"checks": checks, "comic_probe": comic_probe, "lead": lead_info},
                              indent=1, ensure_ascii=False))
    print(f"\n{sum(c['ok'] for c in checks)}/{len(checks)} checks agree")


if __name__ == "__main__":
    main()
