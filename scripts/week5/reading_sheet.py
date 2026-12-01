# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2"]
# ///
"""Build the BLIND reading sheet for the hand check.

Two sets of lines, both written WITHOUT the word-list labels, so the reader
judges the sentence and not the machine's guess:

  census  - every line in which another page names Spider-Man (all of them,
            no sampling: this is the page's headline question)
  random  - RANDOM_N lines drawn uniformly from all other edges that have a
            line, to see whether the word list behaves the same off Spider-Man

Run after link_lines.py:
    uv run scripts/week5/reading_sheet.py
Writes scripts/week5/reading_sheet.tsv. The reader copies it to
hand_labels.tsv and fills the `verdict` column (rules in the README block below).

Verdict rules (what is the relationship between A = the page's subject and
B = the named character, AS STATED IN THIS SENTENCE?):
  FEUD     A and B are on opposite sides: enemies, rivals, they fight, one
           attacks / kills / betrays the other
  ALLY     same side: teammates, partners, friends, mentor, they fight together,
           one helps the other
  FAMILY   related by blood or adoption
  ROMANCE  lovers, dating, married, a romantic interest
  NONE     B is named but the sentence states no A-B relationship (publishing
           history, a list of guest stars, B relates only to a third party)
Several labels may apply (comma-separated). If the sentence is not about A at
all (the name hit the wrong character), the verdict is NONE and the note says why.
"""

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RANDOM_N = 60   # off-Spider-Man lines to read; ~1 hour of reading in total
SEED = 5        # week 5; fixed so the sample is reproducible

lines = pd.read_csv(ROOT / "scripts/week5/out/lines.tsv", sep="\t")

census = lines[(lines.target == "Spider-Man") & lines.found].assign(set="census")
# Shuffle ALL other edges (a fixed population of 1,678, whether or not we found
# a line for them) and walk down the shuffled list taking the first RANDOM_N
# that have a line. Shuffling the full edge list keeps the sample stable if a
# fix elsewhere in the pipeline adds or loses a few lines.
others = lines[lines.target != "Spider-Man"].sample(frac=1, random_state=SEED)
random = others[others.found].head(RANDOM_N).assign(set="random")

sheet = pd.concat([census, random])[["set", "source", "target", "line"]]
sheet.insert(0, "id", range(1, len(sheet) + 1))
sheet["verdict"] = ""
sheet["note"] = ""
out = ROOT / "scripts/week5/reading_sheet.tsv"
sheet.to_csv(out, sep="\t", index=False)
print(f"wrote {out.relative_to(ROOT)}: {len(census)} census + {len(random)} random lines")
