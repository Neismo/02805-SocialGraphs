"""Small, shared helpers for talking to the Wikipedia API and reading wiki-source.

Imported by fetch_fence.py (not run on its own).
"""
import hashlib
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from xml.etree import ElementTree

API = "https://en.wikipedia.org/w/api.php"
# Wikipedia answers 403 without a User-Agent. A descriptive client name, no personal data.
USER_AGENT = "DTU02805-MarvelCategoryCheck/1.1 (university course exercise; serial low-volume requests)"
PAUSE = 1.0          # seconds between calls: we share a university IP with other students


# Every API answer is cached on disk (git-ignored), keyed by its exact query, so a re-run
# reproduces the same numbers without asking Wikipedia again. Delete the folder to refresh.
CACHE_DIR = Path(__file__).resolve().parent / "cache" / "api"


def api(**params):
    """One GET to the MediaWiki API. On 429/5xx we wait as long as the server asks."""
    params = {"format": "json", "formatversion": "2", **params}
    url = f"{API}?{urllib.parse.urlencode(params)}"
    cached = CACHE_DIR / (hashlib.sha1(url.encode()).hexdigest() + ".json")
    if cached.exists():
        return json.loads(cached.read_text())
    data = _get(url)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps(data))
    return data


EXPORT = "https://en.wikipedia.org/w/index.php?title=Special:Export"
XML_NS = "{http://www.mediawiki.org/xml/export-0.11/}"


def export_as_of(titles, when):
    """Wiki-source of each title as it stood at `when` (ISO time, UTC), many pages per call.

    Special:Export with offset=<when>, dir=desc, limit=1 returns, for every page, the newest
    revision at or before <when>. One POST replaces one API request per page -- which
    matters when a shared university IP is being rate-limited.
    Returns {title: {"revid", "timestamp", "text"}}; pages that did not exist yet are absent.
    """
    form = {"pages": "\n".join(titles), "offset": when, "dir": "desc", "limit": "1",
            "action": "submit"}
    body = urllib.parse.urlencode(form).encode()
    cached = CACHE_DIR / ("export-" + hashlib.sha1(body).hexdigest() + ".xml")
    if cached.exists():
        raw = cached.read_bytes()
    else:
        raw = _get(EXPORT, body)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(raw)
    out = {}
    for page in ElementTree.fromstring(raw).iter(XML_NS + "page"):
        rev = page.find(XML_NS + "revision")
        if rev is None:
            continue
        out[page.findtext(XML_NS + "title")] = {
            "revid": int(rev.findtext(XML_NS + "id")),
            "timestamp": rev.findtext(XML_NS + "timestamp"),
            "text": rev.findtext(XML_NS + "text") or "",
        }
    return out


def _get(url, body=None):
    """GET (or POST when `body` is given). JSON is decoded; XML comes back as bytes."""
    request = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT})
    for attempt in range(30):
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                raw = response.read()
            time.sleep(PAUSE)
            if body is not None:
                return raw
            data = json.loads(raw)
            if "error" in data:
                raise RuntimeError(data["error"])
            return data
        except urllib.error.HTTPError as err:
            if err.code in (429, 500, 502, 503, 504):
                wait = int(err.headers.get("retry-after") or 30) + 2
                print(f"    HTTP {err.code}, waiting {wait}s (attempt {attempt + 1})",
                      file=sys.stderr, flush=True)
                time.sleep(wait)
                continue
            raise
    raise RuntimeError(f"gave up on {url}")


# ----------------------------------------------------------------------- links
# [[Target]], [[Target|label]], [[Target#Section|label]]. The label may not contain [[ or ]],
# so [[File:x.jpg|caption with [[Link]]]] yields the inner [[Link]] (a real article link).
# It MAY contain a single [bracketed] bit: Lin Lie's page has [[Miles Morales|Miles [Morales]]].
# Our first regex skipped that one link; check_links_mwparser.py (a real wikitext parser) caught it.
LINK = re.compile(r"\[\[\s*([^\[\]|#]*?)\s*(?:#[^\[\]|]*)?(?:\|(?:[^\[\]]|\[[^\[\]]*\])*)?\]\]")
# Namespaces that are not articles. Article titles may contain a colon ("Mark Hazzard: Merc"
# is a roster page), so we cannot drop every colon; anything else that is not an article
# simply fails to match a page of the folder later on.
NOT_ARTICLE = re.compile(
    r"^(file|image|media|category|template|wikipedia|wp|help|portal|special|talk|user|"
    r"draft|module|mos|wikt|wiktionary|commons|species|meta|mw)\s*:", re.IGNORECASE)
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)       # links inside comments are not rendered
NOWIKI = re.compile(r"<nowiki>.*?</nowiki>", re.DOTALL)


def norm(title):
    """Wikipedia's own title normalisation: spaces, entities, first letter upper-case."""
    title = html.unescape(urllib.parse.unquote(title)).replace("_", " ")
    title = re.sub(r"\s+", " ", title).strip().lstrip(":").strip()
    return title[:1].upper() + title[1:] if title else ""


def linked_titles(wikitext):
    """Every article title linked with [[...]] in this wiki-source (normalised)."""
    text = NOWIKI.sub("", COMMENT.sub("", wikitext))
    out = set()
    for match in LINK.finditer(text):
        raw = match.group(1).strip()
        if raw and not NOT_ARTICLE.match(raw.lstrip(":")):
            out.add(norm(raw))
    return out


def link_snippet(wikitext, targets, width=110):
    """The first [[link]] to any of `targets` (normalised titles), with some context.

    Used to show the actual wiki-source behind an edge, so a reader can check it. The link
    itself is wrapped in guillemets. Returns (snippet, the title the link was written as).
    """
    text = NOWIKI.sub("", COMMENT.sub("", wikitext))
    for match in LINK.finditer(text):
        if norm(match.group(1)) in targets:
            a, b = max(0, match.start() - width), min(len(text), match.end() + width)
            snippet = text[a:match.start()] + "«" + match.group(0) + "»" + text[match.end():b]
            return re.sub(r"\s+", " ", snippet).strip(), norm(match.group(1))
    return None, None
