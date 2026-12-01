"""The four sentiment instruments used in week 7, with one shared output format.

Imported by run_suite.py, run_corpus.py and checks.py (which carry the uv dependency
headers). Every instrument returns, per text, a dict with
    score  in [-1, +1]   (negative ... positive), so the four can share one axis
    label  "pos" / "neu" / "neg"
    detail what produced the number (matched words, class probabilities)

The label rules are the instruments' own conventions, not thresholds we tuned:
    LabMT       mean happiness of the matched words, after Dodds et al.'s 4-6 stop band;
                label = side of 5 (the neutral anchor of the 1-9 rating scale);
                no word left after the stop band -> neu.
    VADER       compound score; +-0.05 are the cut-offs recommended by its authors.
    DistilBERT  argmax of two classes. It has NO neutral class, so it can never say neu.
    RoBERTa     argmax of three classes (negative / neutral / positive).
"""

from __future__ import annotations

import hashlib
import os
import re
import urllib.request
from pathlib import Path

# Downloads (the LabMT list, Hugging Face models) are cached outside the repo.
CACHE = Path(os.environ.get("WEEK7_CACHE", Path.home() / ".cache" / "02805-week7"))

# ---------------------------------------------------------------- LabMT
# Dodds et al. (2011), PLoS ONE 6(12): e26752, Data Set S1 = labMT 1.0 (10,222 words, 1-9 scale).
LABMT_URL = ("https://journals.plos.org/plosone/article/file?type=supplementary"
             "&id=10.1371/journal.pone.0026752.s001")
LABMT_SHA256 = "a78acfd73106e6d69fbd369f1fece3267df7af901ec4a3b8bb8c0c27bb409b5d"
# Dodds et al. drop every word whose average rating is within 1 of the neutral 5 (4 < h < 6):
# "the" and "of" carry no mood but would dominate every average.
STOP_LOW, STOP_HIGH = 4.0, 6.0
# Lowercase words; keep inner apostrophes and hyphens because the list has entries like
# "mother's" and "great-grandfather".
TOKEN = re.compile(r"[a-z0-9]+(?:['\-][a-z0-9]+)*")


def labmt_path() -> Path:
    path = CACHE / "labmt_1.0.txt"
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(LABMT_URL, path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == LABMT_SHA256, f"LabMT file changed: {digest}"
    return path


def load_labmt() -> dict[str, float]:
    """word -> happiness_average. First 3 lines are a title, a subtitle and a blank line."""
    words = {}
    lines = labmt_path().read_text(encoding="utf-8").splitlines()
    header = lines[3].split("\t")
    assert header[:3] == ["word", "happiness_rank", "happiness_average"], header
    for line in lines[4:]:
        cols = line.split("\t")
        words[cols[0]] = float(cols[2])
    return words


def tokens(text: str) -> list[str]:
    return TOKEN.findall(text.lower().replace("’", "'"))


def score_labmt(texts: list[str], lex: dict[str, float] | None = None) -> list[dict]:
    lex = lex or load_labmt()
    out = []
    for text in texts:
        hits = [(w, lex[w]) for w in tokens(text) if w in lex]
        kept = [(w, h) for w, h in hits if not (STOP_LOW < h < STOP_HIGH)]
        if not kept:
            out.append({"score": 0.0, "label": "neu", "h": None, "words": []})
            continue
        h = sum(h for _, h in kept) / len(kept)
        out.append({
            "score": (h - 5) / 4,            # maps the 1..9 scale onto -1..+1
            "label": "pos" if h > 5 else "neg" if h < 5 else "neu",
            "h": h,
            "words": kept,                    # every word that entered the average
        })
    return out


# ---------------------------------------------------------------- VADER
VADER_CUT = 0.05   # Hutto & Gilbert's recommended threshold on the compound score


def score_vader(texts: list[str]) -> list[dict]:
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
    analyzer = SentimentIntensityAnalyzer()
    out = []
    for text in texts:
        c = analyzer.polarity_scores(text)["compound"]
        words = [(w, analyzer.lexicon[w.lower()]) for w in re.findall(r"[\w'-]+", text)
                 if w.lower() in analyzer.lexicon]
        out.append({
            "score": c,
            "label": "pos" if c >= VADER_CUT else "neg" if c <= -VADER_CUT else "neu",
            "words": words,   # lexicon hits before VADER's rules (negation, 'but', caps) adjust them
        })
    return out


# ---------------------------------------------------------------- transformers
# Model ids and the exact Hugging Face commits we ran, so the numbers can be reproduced.
DISTILBERT = ("distilbert/distilbert-base-uncased-finetuned-sst-2-english",
              "714eb0fa89d2f80546fda750413ed43d93601a13")
ROBERTA = ("cardiffnlp/twitter-roberta-base-sentiment-latest",
           "3216a57f2a0d9c45a2e6c20157c20c49fb4bf9c7")
BATCH = 32          # sentences per forward pass; changes speed only, not the scores
MAX_TOKENS = 512    # both models' input limit; longer inputs are truncated (only matters for whole pages)


def _classifier(model_id: str, revision: str):
    import torch
    from transformers import pipeline
    torch.manual_seed(0)  # inference is deterministic; the seed is here only for completeness
    return pipeline("text-classification", model=model_id, revision=revision,
                    top_k=None, device="cpu", truncation=True, max_length=MAX_TOKENS)


def _probabilities(model_id: str, revision: str, texts: list[str]) -> list[dict[str, float]]:
    clf = _classifier(model_id, revision)
    # Feed the texts shortest-first so each batch pads to a similar length (much faster on CPU),
    # then put the results back in the original order. Order does not change any score.
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    raw = clf([texts[i] for i in order], batch_size=BATCH)
    out = [None] * len(texts)
    for i, row in zip(order, raw):
        out[i] = {d["label"].lower(): float(d["score"]) for d in row}
    return out


def score_distilbert(texts: list[str]) -> list[dict]:
    out = []
    for p in _probabilities(*DISTILBERT, texts):
        pos, neg = p["positive"], p["negative"]
        out.append({"score": pos - neg, "label": "pos" if pos > neg else "neg",
                    "p": {"neg": neg, "pos": pos}})
    return out


def score_roberta(texts: list[str]) -> list[dict]:
    out = []
    for p in _probabilities(*ROBERTA, texts):
        label = max(p, key=p.get)  # 'negative' / 'neutral' / 'positive'
        out.append({"score": p["positive"] - p["negative"], "label": label[:3],
                    "p": {"neg": p["negative"], "neu": p["neutral"], "pos": p["positive"]}})
    return out


INSTRUMENTS = {
    "labmt": score_labmt,
    "vader": score_vader,
    "distilbert": score_distilbert,
    "roberta": score_roberta,
}
NAMES = {
    "labmt": "LabMT 1.0 word list",
    "vader": "VADER 3.3.2",
    "distilbert": "DistilBERT SST-2",
    "roberta": "Twitter-RoBERTa (3-class)",
}
