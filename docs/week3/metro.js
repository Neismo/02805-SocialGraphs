/* Week 3 · Marvel Metro — page script.
   Everything drawn here comes from data/network.json and data/closures.json, which
   scripts/week3/journeys.py and closures.py write. The planner runs its own BFS in the
   browser (bfs() below); scripts/week3/check_planner.py checks it against Python. */
(function () {
  "use strict";
  const SVGNS = "http://www.w3.org/2000/svg";
  const $ = (sel, root = document) => root.querySelector(sel);
  const el = (tag, attrs = {}, text) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    if (text != null) e.textContent = text;
    return e;
  };
  const sv = (tag, attrs = {}, text) => {
    const e = document.createElementNS(SVGNS, tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    if (text != null) e.textContent = text;
    return e;
  };
  const fmt = (x) => x.toLocaleString("en-US");

  /* ------------------------------------------------------------------ graph */
  let NET, CLO, nodes, outAdj, inAdj, undAdj, byLabel;

  function buildAdjacency(net) {
    const n = net.nodes.length;
    const out = Array.from({ length: n }, () => []);
    const inn = Array.from({ length: n }, () => []);
    const und = Array.from({ length: n }, () => new Set());
    for (const [a, b] of net.edges) {
      out[a].push(b); inn[b].push(a);
      und[a].add(b); und[b].add(a);   // two-way: a link either way is one track
    }
    return { out, inn, und: und.map((s) => [...s].sort((x, y) => x - y)) };
  }

  /* Breadth-first search from src over `adj`, skipping closed stations.
     dist[v] = stops from src (-1 = no route), sigma[v] = number of shortest routes. */
  function bfs(adj, src, closed = new Set()) {
    const n = adj.length;
    const dist = new Int32Array(n).fill(-1);
    const sigma = new Float64Array(n);
    if (closed.has(src)) return { dist, sigma };
    dist[src] = 0; sigma[src] = 1;
    const queue = [src];
    for (let h = 0; h < queue.length; h++) {
      const v = queue[h];
      for (const w of adj[v]) {
        if (closed.has(w)) continue;
        if (dist[w] < 0) { dist[w] = dist[v] + 1; queue.push(w); }
        if (dist[w] === dist[v] + 1) sigma[w] += sigma[v];
      }
    }
    return { dist, sigma };
  }

  /* One shortest route src -> dst, walking back from dst. Among equally short routes we
     take the alphabetically first station at each step, so the answer is stable. */
  function route(adjBack, res, dst) {
    if (res.dist[dst] < 0) return null;
    const path = [dst];
    let v = dst;
    while (res.dist[v] > 0) {
      let best = -1;
      for (const u of adjBack[v]) if (res.dist[u] === res.dist[v] - 1 && (best < 0 || u < best)) best = u;
      path.push(best); v = best;
    }
    return path.reverse();
  }

  function ringCounts(dist, closed, self) {
    const c = []; let none = 0;
    dist.forEach((d, v) => {
      if (v === self || closed.has(v)) return;
      if (d < 0) none++; else c[d] = (c[d] || 0) + 1;
    });
    return { rings: Array.from(c, (x) => x || 0), none };
  }

  // exposed for scripts/week3/check_planner.py
  window.metro = { bfs, route, ringCounts, buildAdjacency, ready: false };

  /* ------------------------------------------------------------- labels */
  function splitLabel(l) {
    const m = l.match(/^(.*?)\s*\(([^)]*)\)$/);
    return m ? [m[1], "(" + m[2] + ")"] : [l, ""];
  }

  /* ============================================================ hero map */
  function drawHeroMap() {
    const host = $("#hero-map");
    if (!host) return;
    const W = 960, H = 450;
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
      "aria-labelledby": "hero-map-title" });
    svg.appendChild(sv("title", { id: "hero-map-title" },
      "Schematic map: the three longest one-way journeys to Spider-Man, four stops each, and five stations whose only track runs to Spider-Man."));
    const hub = [640, 225];
    const colours = ["#008a17", "#6a4ce2", "#ec4647"];
    // three approaches drawn at 0 and +-45 degrees: [polyline, station positions]
    const layouts = [
      { pts: [[60, 75], [490, 75], hub], at: [[60, 75], [230, 75], [400, 75], [565, 150]],
        lab: ["above", "below", "above", "left"] },
      { pts: [[60, 225], hub], at: [[60, 225], [190, 225], [320, 225], [450, 225]],
        lab: ["above", "below", "above", "below"] },
      { pts: [[60, 375], [490, 375], hub], at: [[60, 375], [230, 375], [400, 375], [565, 300]],
        lab: ["below", "above", "below", "left"] },
    ];
    // order the three journeys so the one with the most routes sits in the middle
    const far = NET.far.to_sm.slice().sort((a, b) => a.routes - b.routes);
    const order = [far[0], far[2], far[1]].filter(Boolean);

    const gLines = sv("g"), gSt = sv("g"), gLab = sv("g");
    svg.append(gLines, gSt, gLab);

    // the five single-track spurs (stranded if Spider-Man closes)
    const spurDirs = [[0, -1], [0.7071, -0.7071], [1, 0], [0.7071, 0.7071], [0, 1]];
    const spurLen = [118, 140, 150, 140, 118];
    NET.sm_close.stranded.forEach((id, i) => {
      const [dx, dy] = spurDirs[i];
      const x = hub[0] + dx * spurLen[i], y = hub[1] + dy * spurLen[i];
      gLines.appendChild(sv("line", { x1: hub[0], y1: hub[1], x2: x, y2: y,
        stroke: "#8b8f98", "stroke-width": 7, "stroke-linecap": "round" }));
      gSt.appendChild(sv("circle", { cx: x, cy: y, r: 8, fill: "#ffd23f", stroke: "#16181d", "stroke-width": 3 }));
      const [main, sub] = splitLabel(nodes[id].l);
      let tx = x, ty = y, anchor = "start";
      if (dx === 0) { anchor = "middle"; ty = dy < 0 ? y - 16 : y + 28; }
      else { tx = x + 14; ty = y + 5; }
      const t = sv("text", { x: tx, y: ty, "text-anchor": anchor, class: "map-label" }, main);
      gLab.appendChild(t);
      if (sub) gLab.appendChild(sv("text", { x: tx, y: ty + 16, "text-anchor": anchor, class: "map-label small" }, sub));
    });

    order.forEach((f, li) => {
      const L = layouts[li];
      gLines.appendChild(sv("polyline", { points: L.pts.map((p) => p.join(",")).join(" "),
        fill: "none", stroke: colours[li], "stroke-width": 9, "stroke-linejoin": "round", "stroke-linecap": "round" }));
      f.route.slice(0, -1).forEach((id, k) => {
        const [x, y] = L.at[k];
        const terminus = k === 0;
        if (terminus) {
          gSt.appendChild(sv("rect", { x: x - 4, y: y - 14, width: 8, height: 28, rx: 2, fill: colours[li] }));
        } else {
          gSt.appendChild(sv("circle", { cx: x, cy: y, r: 7, fill: "#fff", stroke: colours[li], "stroke-width": 4 }));
        }
        const [main, sub] = splitLabel(nodes[id].l);
        const pos = L.lab[k];
        let tx = x, ty, anchor = "middle";
        if (pos === "above") ty = y - (sub ? 36 : 20);
        else if (pos === "below") ty = y + 32;
        else {
          // left of the station; if the line arrives from below-left, lift the two-line label clear of it
          const fromBelow = k > 0 && L.at[k - 1][1] > y;
          anchor = "end"; tx = x - 16; ty = fromBelow && sub ? y - 12 : y + 4;
        }
        if (k === 0) { anchor = "start"; tx = x - 6; }
        gLab.appendChild(sv("text", { x: tx, y: ty, "text-anchor": anchor, class: "map-label" }, main));
        if (sub) gLab.appendChild(sv("text", { x: tx, y: ty + 16, "text-anchor": anchor, class: "map-label small" }, sub));
      });
    });
    // the interchange itself
    gSt.appendChild(sv("circle", { cx: hub[0], cy: hub[1], r: 22, fill: "#fff", stroke: "#16181d", "stroke-width": 6 }));
    gLab.appendChild(sv("text", { x: hub[0] - 32, y: hub[1] - 14, "text-anchor": "end", class: "map-hub" }, nodes[NET.spidey].l));
    host.appendChild(svg);
    // on a phone the map scrolls sideways: start with the interchange in view
    requestAnimationFrame(() => {
      if (host.scrollWidth > host.clientWidth) {
        const scale = host.scrollWidth / W;
        host.scrollLeft = hub[0] * scale - host.clientWidth / 2;
      }
    });
  }

  /* ============================================================ planner */
  const state = { from: null, to: null, mode: "one", closed: new Set() };

  function resolve(text) {
    const t = (text || "").trim().toLowerCase();
    if (!t) return null;
    if (byLabel.has(t)) return byLabel.get(t);
    const hit = nodes.findIndex((n) => n.l.toLowerCase().startsWith(t));
    if (hit >= 0) return hit;
    const any = nodes.findIndex((n) => n.l.toLowerCase().includes(t));
    return any >= 0 ? any : null;
  }

  function setupPlanner() {
    const dl = $("#stations");
    nodes.forEach((n) => dl.appendChild(el("option", { value: n.l })));
    const fromIn = $("#from"), toIn = $("#to");
    const go = () => {
      state.from = resolve(fromIn.value);
      state.to = resolve(toIn.value);
      [state.from, state.to].forEach((v) => state.closed.delete(v));
      renderPlanner();
    };
    fromIn.addEventListener("change", go);
    toIn.addEventListener("change", go);
    fromIn.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
    toIn.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
    document.querySelectorAll("[data-mode]").forEach((b) =>
      b.addEventListener("click", () => { state.mode = b.dataset.mode; renderPlanner(); }));
    $("#swap").addEventListener("click", () => {
      [fromIn.value, toIn.value] = [toIn.value, fromIn.value]; go();
    });
    document.querySelectorAll("[data-pick]").forEach((b) => b.addEventListener("click", () => {
      const [f, t, m] = b.dataset.pick.split("|");
      fromIn.value = f; toIn.value = t;
      if (m) state.mode = m;
      state.closed.clear();
      go();
    }));
    fromIn.value = "Thena"; toIn.value = "Spider-Man";
    go();
  }

  function reasonNoRoute(a, b, mode, closed) {
    const openOut = (v) => outAdj[v].filter((w) => !closed.has(w)).length;
    const openIn = (v) => inAdj[v].filter((w) => !closed.has(w)).length;
    const und = bfs(undAdj, a, closed);
    const twoWay = und.dist[b];
    if (mode === "one") {
      let why;
      if (openOut(a) === 0) why = `${nodes[a].l}'s page links to no other character in the roster${closed.size ? " that is still open" : ""}.`;
      else if (openIn(b) === 0) why = `No open page links to ${nodes[b].l}.`;
      else why = `No chain of links starting on ${nodes[a].l}'s page reaches ${nodes[b].l}'s page.`;
      const alt = twoWay >= 0 ? ` With two-way tracks it is ${twoWay} stop${twoWay === 1 ? "" : "s"}.` : " Not even with two-way tracks.";
      return why + alt;
    }
    const intact = bfs(undAdj, a).dist[b];
    if (intact >= 0) return "The closures you made cut these two stations apart.";
    const iso = nodes.filter((n) => n.k === 0).length, main = nodes.filter((n) => n.g).length;
    if (undAdj[a].length === 0) return `${nodes[a].l} has no links in either direction (one of the ${iso} isolated characters).`;
    if (undAdj[b].length === 0) return `${nodes[b].l} has no links in either direction (one of the ${iso} isolated characters).`;
    return `These two stations sit in different pieces of the network: one of them is outside the ${main}-station main network.`;
  }

  function renderPlanner() {
    document.querySelectorAll("[data-mode]").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.mode === state.mode)));
    const out = $("#route"), board = $("#rings");
    out.innerHTML = ""; board.innerHTML = "";
    const { from: a, to: b, mode, closed } = state;
    if (a == null || b == null) {
      out.appendChild(el("div", { class: "summary" }, "Unknown station — pick a name from the list."));
      return;
    }
    const fwd = mode === "one" ? outAdj : undAdj;
    const back = mode === "one" ? inAdj : undAdj;
    const res = bfs(fwd, a, closed);
    const path = a === b ? [a] : route(back, res, b);

    const summary = el("div", { class: "summary" });
    if (!path) {
      summary.textContent = "No service";
      summary.appendChild(el("span", { class: "why" }, reasonNoRoute(a, b, mode, closed)));
    } else {
      const n = path.length - 1, s = res.sigma[b];
      summary.textContent = `${n} stop${n === 1 ? "" : "s"}`;
      const how = mode === "one" ? "following the links as written on each page" : "on two-way tracks";
      summary.appendChild(el("span", { class: "why" },
        `${how}; ${fmt(s)} equally short route${s === 1 ? "" : "s"}${s > 1 ? " (showing the alphabetically first)" : ""}.`));
    }
    out.appendChild(summary);

    if (path) {
      const ol = el("ol", { class: "stops", style: `--line:${mode === "one" ? "var(--l-blue)" : "var(--l-green)"}` });
      path.forEach((v, i) => {
        const li = el("li");
        const end = i === 0 || i === path.length - 1;
        if (end) li.classList.add("end"); else if (nodes[v].x) li.classList.add("ix");
        li.appendChild(el("span", { class: "dot", "aria-hidden": "true" }));
        const st = el("span", { class: "st" }, nodes[v].l);
        const meta = `links to ${nodes[v].o}, linked from ${nodes[v].i}` + (nodes[v].x ? ", interchange" : "");
        st.appendChild(el("small", {}, meta));
        li.appendChild(st);
        if (!end) {
          const btn = el("button", { type: "button", "aria-label": `Close ${nodes[v].l}` }, "Close");
          btn.addEventListener("click", () => { state.closed.add(v); renderPlanner(); });
          li.appendChild(btn);
        } else li.appendChild(el("span"));
        ol.appendChild(li);
      });
      out.appendChild(ol);
    }
    if (mode === "one" && a !== b) {
      const ret = bfs(outAdj, b, closed).dist[a];
      out.appendChild(el("p", { class: "muted", style: "margin:10px 0 0;font-size:16px" },
        `Return trip, ${nodes[b].l} → ${nodes[a].l}, following the links: ` +
        (ret >= 0 ? `${ret} stop${ret === 1 ? "" : "s"}.` : "no service.")));
    }
    if (closed.size) {
      const wrap = el("div", { class: "closed-list" });
      const nt = el("div", { class: "notice" });
      nt.appendChild(el("div", { class: "bar" }));
      const body = el("div", { class: "body" });
      const title = el("div", { class: "title" }, "Service disruption");
      title.append(el("span", { class: "sep" }, "·"), `${closed.size} closed`);
      body.appendChild(title);
      [...closed].forEach((v) => {
        const btn = el("button", { type: "button" }, `Reopen ${nodes[v].l}`);
        btn.addEventListener("click", () => { closed.delete(v); renderPlanner(); });
        body.appendChild(btn);
      });
      const all = el("button", { type: "button" }, "Reopen all");
      all.addEventListener("click", () => { closed.clear(); renderPlanner(); });
      body.appendChild(all);
      nt.appendChild(body); wrap.appendChild(nt); out.appendChild(wrap);
    }

    // departures board: how far is every station from the destination?
    const toDest = bfs(mode === "one" ? inAdj : undAdj, b, closed);
    const { rings, none } = ringCounts(toDest.dist, closed, b);
    board.appendChild(el("div", { class: "head" }, `Journeys to ${nodes[b].l}`));
    const t = el("table");
    rings.forEach((c, d) => {
      if (d === 0) return;
      const tr = el("tr");
      tr.append(el("td", {}, `${d} stop${d === 1 ? "" : "s"}`), el("td", {}, fmt(c)));
      t.appendChild(tr);
    });
    const tr = el("tr");
    tr.append(el("td", {}, "No service"), el("td", {}, fmt(none)));
    t.appendChild(tr);
    if (closed.size) {
      const tc = el("tr");
      tc.append(el("td", {}, "Closed"), el("td", {}, fmt(closed.size)));
      t.appendChild(tc);
    }
    board.appendChild(t);
    board.appendChild(el("div", { class: "note" }, mode === "one"
      ? `Counted over all ${nodes.length} characters, following links towards ${nodes[b].l}'s page.`
      : `Counted over all ${nodes.length} characters on two-way tracks. "No service" includes the ${nodes.filter((n) => n.k === 0).length} isolated characters and the stations outside the main network.`));
  }

  /* ===================================================== disruption board */
  function drawBoard() {
    const tb = $("#board-rows");
    if (!tb) return;
    const pct = (x) => (100 * x).toFixed(1) + "%";
    NET.board.forEach((r) => {
      const tr = el("tr");
      if (r.id === NET.spidey) tr.classList.add("hl");
      const cut = r.cut_off.map((i) => nodes[i].l).join(", ");
      tr.append(
        el("td", {}, nodes[r.id].l),
        el("td", { class: "num" }, String(r.k)),
        el("td", { class: "num" }, pct(r.b)),
        el("td", { class: "num" }, pct(r.need)),
        el("td", { class: "num" }, (r.need / r.b).toFixed(2)),
        el("td", { class: "wide" }, r.stranded ? `${r.stranded}: ${cut}` : "0"));
      tb.appendChild(tr);
    });
  }

  function drawPieces() {
    const host = $("#pieces");
    if (!host) return;
    const byId = new Map(nodes.map((n, i) => [n.id, i]));
    CLO.pieces.forEach((p, i) => {
      const li = el("li");
      const names = p.slice(0, 6).map((id) => nodes[byId.get(id)].l);   // best-connected first
      li.appendChild(el("strong", {}, `${p.length} stations`));
      li.appendChild(document.createTextNode(
        (i === 0 ? " (the main piece): " : ": ") + names.join(", ") + (p.length > 6 ? ", …" : "")));
      host.appendChild(li);
    });
  }

  /* ===================================================== closures chart */
  const SERIES = [
    { key: "betweenness_rerank", name: "Betweenness, re-ranked after each closure", colour: "#257de0" },
    { key: "degree_rerank", name: "Degree, re-ranked after each closure", colour: "#f47230" },
  ];
  const XMAX = 180;
  let chartK = 0;

  function drawChart() {
    const host = $("#chart");
    if (!host) return;
    host.innerHTML = "";
    const W = Math.max(320, host.clientWidth);
    const narrow = W < 560;
    const H = Math.round(Math.min(460, Math.max(320, W * 0.56)));
    const m = { l: narrow ? 40 : 52, r: narrow ? 12 : 24, t: 14, b: 44 };
    const N = CLO.N;
    const x = (k) => m.l + (k / XMAX) * (W - m.l - m.r);
    const y = (s) => m.t + (1 - s / 280) * (H - m.t - m.b);
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img",
      "aria-label": "Stations still in the largest connected piece, against the number of stations closed, for four closing orders." });
    const ax = sv("g", { class: "axis" });
    for (let s = 0; s <= 250; s += 50) {
      ax.appendChild(sv("line", { x1: m.l, x2: W - m.r, y1: y(s), y2: y(s), class: s === 0 ? "base" : "" }));
      ax.appendChild(sv("text", { x: m.l - 8, y: y(s) + 4, "text-anchor": "end" }, String(s)));
    }
    const step = narrow ? 40 : 20;
    for (let k = 0; k <= XMAX; k += step) {
      ax.appendChild(sv("text", { x: x(k), y: H - m.b + 20, "text-anchor": "middle" }, String(k)));
    }
    ax.appendChild(sv("text", { x: (m.l + W - m.r) / 2, y: H - 6, "text-anchor": "middle" }, "stations closed"));
    svg.appendChild(ax);
    // half-the-network reference
    svg.appendChild(sv("line", { x1: m.l, x2: W - m.r, y1: y(N / 2), y2: y(N / 2), stroke: "#16181d", "stroke-width": 1 }));

    const area = (lo, hi) => {
      let d = "";
      for (let k = 0; k <= XMAX; k++) d += (k ? "L" : "M") + x(k) + "," + y(hi[k]);
      for (let k = XMAX; k >= 0; k--) d += "L" + x(k) + "," + y(lo[k]);
      return d + "Z";
    };
    const line = (arr) => {
      let d = "";
      for (let k = 0; k <= XMAX; k++) d += (k ? "L" : "M") + x(k) + "," + y(arr[k]);
      return d;
    };
    svg.appendChild(sv("path", { d: area(CLO.random.lo, CLO.random.hi), fill: "#8b8f98", opacity: 0.18 }));
    svg.appendChild(sv("path", { d: line(CLO.random.mean), fill: "none", stroke: "#8b8f98", "stroke-width": 2 }));
    svg.appendChild(sv("path", { d: area(CLO.null_btw.lo, CLO.null_btw.hi), fill: "#257de0", opacity: 0.13 }));
    svg.appendChild(sv("path", { d: line(CLO.null_btw.mean), fill: "none", stroke: "#257de0", "stroke-width": 2, "stroke-dasharray": "6 5" }));
    SERIES.slice().reverse().forEach((s) => {
      svg.appendChild(sv("path", { d: line(CLO.lines[s.key].sizes), fill: "none", stroke: s.colour,
        "stroke-width": 2.5, "stroke-linejoin": "round" }));
    });
    // split-in-half markers (interchange circles) with their closure counts
    const mean = (a) => a.reduce((p, c) => p + c, 0) / a.length;
    const marks = [
      { k: CLO.lines.betweenness_rerank.half, c: "#257de0", lab: String(CLO.lines.betweenness_rerank.half), dy: 22, anchor: "end", dx: -6 },
      { k: CLO.lines.degree_rerank.half, c: "#f47230", lab: String(CLO.lines.degree_rerank.half), dy: 22, anchor: "start", dx: 6 },
      { k: mean(CLO.null_btw.half), c: "#257de0", lab: "", dy: 0, anchor: "middle", dx: 0, ghost: true },   // value in the legend
      { k: mean(CLO.random.half), c: "#8b8f98", lab: mean(CLO.random.half).toFixed(0), dy: -12, anchor: "middle", dx: 0 },
    ];
    marks.forEach((mk) => {
      svg.appendChild(sv("circle", { cx: x(mk.k), cy: y(N / 2), r: 6, fill: "#fff",
        stroke: mk.c, "stroke-width": 3, "stroke-dasharray": mk.ghost ? "3 2" : "" }));
      if (mk.lab) svg.appendChild(sv("text", { x: x(mk.k) + mk.dx, y: y(N / 2) + mk.dy, "text-anchor": mk.anchor, class: "lbl" }, mk.lab));
    });
    // cursor
    const cur = sv("g");
    svg.appendChild(cur);
    host.appendChild(svg);
    const drawCursor = () => {
      cur.innerHTML = "";
      cur.appendChild(sv("line", { x1: x(chartK), x2: x(chartK), y1: m.t, y2: H - m.b, stroke: "#16181d", "stroke-width": 1, opacity: 0.5 }));
      const pts = [
        [CLO.lines.betweenness_rerank.sizes[chartK], "#257de0"],
        [CLO.lines.degree_rerank.sizes[chartK], "#f47230"],
        [CLO.random.mean[chartK], "#8b8f98"],
      ];
      pts.forEach(([s, c]) => cur.appendChild(sv("circle", { cx: x(chartK), cy: y(s), r: 5, fill: c, stroke: "#fff", "stroke-width": 2 })));
    };
    drawCursor();
    host._drawCursor = drawCursor;
  }

  function setupSlider() {
    const input = $("#k"), outp = $("#k-out");
    if (!input) return;
    input.max = XMAX;
    chartK = CLO.lines.betweenness_rerank.half;   // open on the moment it splits in half
    const byId = new Map(nodes.map((n, i) => [n.id, n.l]));
    const update = () => {
      chartK = +input.value;
      outp.value = chartK;
      $("#chart")._drawCursor && $("#chart")._drawCursor();
      const rows = $("#readout-rows");
      rows.innerHTML = "";
      const add = (k, v, n) => {
        const r = el("div", { class: "row" });
        r.append(el("span", { class: "k" }, k), el("span", { class: "v big" }, v), el("span", { class: "n" }, n));
        rows.appendChild(r);
      };
      SERIES.forEach((s) => {
        const L = CLO.lines[s.key];
        const last = chartK ? byId.get(L.order[chartK - 1]) : "—";
        add(s.name, fmt(L.sizes[chartK]), chartK ? `closure #${chartK}: ${last}` : "nothing closed yet");
      });
      add("Betweenness, re-ranked, on shuffled networks", CLO.null_btw.mean[chartK].toFixed(1), `mean of ${CLO.null_btw.half.length} shuffles`);
      add("Random order", CLO.random.mean[chartK].toFixed(1), `mean of ${fmt(CLO.random.half.length)} orders`);
    };
    input.addEventListener("input", update);
    input.value = chartK;
    update();
  }

  /* ============================================================ boot */
  async function boot() {
    const [net, clo] = await Promise.all([
      fetch("data/network.json").then((r) => r.json()),
      fetch("data/closures.json").then((r) => r.json()),
    ]);
    NET = net; CLO = clo; nodes = net.nodes;
    ({ out: outAdj, inn: inAdj, und: undAdj } = buildAdjacency(net));
    byLabel = new Map(nodes.map((n, i) => [n.l.toLowerCase(), i]));
    Object.assign(window.metro, { net, outAdj, inAdj, undAdj, ready: true });
    drawHeroMap();
    setupPlanner();
    drawBoard();
    drawPieces();
    drawChart();
    setupSlider();
    let t;
    window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(drawChart, 120); });
    // line-strip: mark the section in view
    const links = [...document.querySelectorAll(".strip a")];
    const obs = new IntersectionObserver((es) => es.forEach((e) => {
      if (e.isIntersecting) links.forEach((a) => a.classList.toggle("here", a.getAttribute("href") === "#" + e.target.id));
    }), { rootMargin: "-40% 0px -55% 0px" });
    document.querySelectorAll("main section[id]").forEach((s) => obs.observe(s));
  }
  boot().catch((e) => {
    console.error(e);
    const p = $("#load-error");
    if (p) p.hidden = false;
  });
})();
