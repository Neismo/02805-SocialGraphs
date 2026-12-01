"""Load the 303 Marvel pages and cut them into labelled sentences.

Shared by run_corpus.py and checks.py. No third-party dependencies.

A sentence record is (page, section, text). `section` is one of
    lead, publication, plot, powers, character, reception, versions, media, other
(lines under References / External links / Notes / ... are dropped: they are citations, not prose).
"""

from __future__ import annotations

import re
import urllib.parse
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
# The raw corpus is NOT in the repo. Put a copy at data/marvel_pages.zip (git-ignored)
# or pass --zip to the scripts.
DEFAULT_ZIP = REPO / "data" / "marvel_pages.zip"
NODES = REPO / "docs" / "data" / "week1_nodes.tsv"

# A heading is a short line that follows a blank line and does not end like a sentence.
HEADING_MAX_WORDS = 8
SENTENCE_END = re.compile(r'[.!?:;,"”)]$')
# The course's own splitter (week 7, section 2): cut after . ! or ? followed by whitespace.
SPLIT = re.compile(r"(?<=[.!?])\s+")
# Shorter pieces are mostly leftovers of the splitter ("Vol. 2", "Jr.") or list fragments.
MIN_WORDS = 4

# Top-level headings and the section type they open. Any heading NOT in this table is a
# subsection (a storyline title like "Secret Invasion" or "Death") and inherits the type of
# the section it sits in -- except under reception: there an unknown heading is more often the
# next top-level section ("Other characters named ...", "Merchandising") than a reception
# subsection, so it becomes "other". Reception therefore only holds text that sits directly
# under one of the reception headings below.
SECTION_OF = {}
for kind, heads in {
    "plot": ["fictional character biography", "fictional character biographies", "biography",
             "fictional biography", "character biography", "character biographies",
             "fictional history", "fictional character history", "character history",
             "fictional team history", "history"],
    "reception": ["reception", "critical response", "critical reception", "literary reception",
                  "accolades", "cultural impact and legacy", "legacy", "reception and legacy",
                  "impact", "cultural impact", "cultural impact and reception",
                  "sexuality and reception"],
    "publication": ["publication history", "publishing history", "creation", "concept and creation",
                    "development", "creation and development", "creation and conception",
                    "conception and creation", "artistic conception", "background and creation"],
    "powers": ["powers and abilities", "abilities", "powers", "equipment", "powers and equipment",
               "abilities and equipment", "powers, abilities, and equipment", "power and abilities",
               "abilities and accessories", "powers, skills, and equipment"],
    "character": ["characterization", "personality", "personality and motivations",
                  "themes and motifs", "supporting characters", "enemies", "allies",
                  "romantic interests", "personality and motivation", "personality and themes",
                  "personality and mental health"],
    "versions": ["other versions", "alternate versions"],
    "media": ["in other media", "television", "film", "video games", "merchandise",
              "miscellaneous", "marvel cinematic universe", "novels", "toys", "music"],
    "drop": ["references", "external links", "notes", "see also", "bibliography",
             "collected editions", "volumes", "further reading", "footnotes", "citations",
             "notes and references", "sources", "character bibliographies"],
}.items():
    for h in heads:
        SECTION_OF[h] = kind


def load_pages(zip_path: Path = DEFAULT_ZIP) -> dict[str, str]:
    """The course's loading snippet: keys are exactly the node_ids of the network files."""
    with zipfile.ZipFile(zip_path) as z:
        return {
            urllib.parse.unquote(n.split("/")[-1][:-4]): z.read(n).decode("utf-8")
            for n in z.namelist()
            if n.endswith(".txt") and "README" not in n
        }


def load_node_names() -> dict[str, str]:
    """node_id -> display name, read from the week-1 node file (every node, isolates included)."""
    names = {}
    for line in NODES.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or line.startswith("node_id\t"):
            continue
        cols = line.split("\t")
        names[cols[0]] = cols[1]
    return names


def is_heading(lines: list[str], i: int) -> bool:
    s = lines[i].strip()
    return (bool(s) and i > 0 and lines[i - 1].strip() == ""
            and len(s.split()) <= HEADING_MAX_WORDS and not SENTENCE_END.search(s))


def sentences(page_text: str) -> list[tuple[str, str]]:
    """[(section, sentence)] for one page."""
    out, section = [], "lead"
    lines = page_text.split("\n")
    for i, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        if is_heading(lines, i):
            fallback = "other" if section == "reception" else section
            section = SECTION_OF.get(s.lower(), fallback)
            continue
        if section == "drop":
            continue
        for sent in SPLIT.split(s):
            if len(sent.split()) >= MIN_WORDS:
                out.append((section, sent))
    return out


def corpus_sentences(zip_path: Path = DEFAULT_ZIP) -> list[dict]:
    pages = load_pages(zip_path)
    rows = []
    for page in sorted(pages):
        for section, text in sentences(pages[page]):
            rows.append({"page": page, "section": section, "text": text})
    return rows
