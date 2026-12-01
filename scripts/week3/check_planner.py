# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright>=1.55"]
# ///
"""Week 3: is the in-browser journey planner right? Check its JavaScript BFS against Python.

The planner (docs/week3/metro.js) has its own BFS, written separately from the Python
analysis. This script serves docs/ locally, opens the page in headless Chromium, runs
the page's own bfs() and compares with what journeys.py wrote to network.json.
Appends its results to docs/week3/data/checks.json, so run it AFTER checks.py.

Run:  uv run scripts/week3/check_planner.py
(needs a Playwright Chromium: `uv run --with playwright playwright install chromium`)
"""
import functools
import http.server
import json
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

DOCS = Path(__file__).resolve().parents[2] / "docs"
DATA = DOCS / "week3" / "data"

JS = """() => {
  const m = window.metro, net = m.net, S = net.spidey;
  const rings = (adj) => m.ringCounts(m.bfs(adj, S).dist, new Set(), -1).rings;
  // mean two-way distance over all pairs in the main network, by the planner's BFS
  const giant = net.nodes.map((n, i) => n.g ? i : -1).filter((i) => i >= 0);
  let tot = 0, pairs = 0;
  for (const s of giant) {
    const d = m.bfs(m.undAdj, s).dist;
    for (const t of giant) if (t !== s) { tot += d[t]; pairs++; }
  }
  const far = net.far.to_sm.map((f) => {
    const r = m.bfs(m.outAdj, f.id);
    return { stops: r.dist[S], routes: r.sigma[S] };
  });
  // close Spider-Man: how many of the main network lose every route to Hulk?
  const hulk = net.nodes.findIndex((n) => n.id === "Hulk");
  const closed = new Set([S]);
  const cut = giant.filter((v) => v !== S && v !== hulk && m.bfs(m.undAdj, hulk, closed).dist[v] < 0).length;
  return { two_way: rings(m.undAdj), to_sm: rings(m.inAdj), from_sm: rings(m.outAdj),
           aspl: tot / pairs, far, cut };
}"""


def main():
    net = json.loads((DATA / "network.json").read_text())
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):          # no request log on stdout
            pass

    handler = functools.partial(Quiet, directory=str(DOCS))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/week3/"
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url, wait_until="networkidle")
        page.wait_for_function("window.metro && window.metro.ready")
        got = page.evaluate(JS)
        b.close()
    srv.shutdown()

    results = []

    def check(name, how, got_, want):
        ok = got_ == want
        results.append(dict(name=name, how=how, got=str(got_), want=str(want), ok=ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {got_} vs {want}  [{how}]")

    for key in ("two_way", "to_sm", "from_sm"):
        # both lists start with ring 0 = Spider-Man himself
        check(f"planner rings around Spider-Man ({key})", "JavaScript BFS vs Python",
              got[key], net["rings"][key])
    check("planner mean two-way journey", "JavaScript BFS over all pairs vs Python",
          f"{got['aspl']:.2f}", net["headline"]["aspl"])
    check("planner farthest one-way journeys", "JavaScript BFS vs Python (stops, number of routes)",
          [(f["stops"], int(f["routes"])) for f in got["far"]],
          [(f["stops"], f["routes"]) for f in net["far"]["to_sm"]])
    check("planner: closing Spider-Man strands", "JavaScript BFS with a closure vs Python",
          got["cut"], len(net["sm_close"]["stranded"]))
    check("page loads without script errors", "headless Chromium", errors, [])

    path = DATA / "checks.json"
    old = [r for r in json.loads(path.read_text()) if not r["name"].startswith("planner")
           and r["name"] != "page loads without script errors"]
    path.write_text(json.dumps(old + results, indent=1))
    if not all(r["ok"] for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
