// Week 5 · The Daily Bugle — figure, wire and morgue.
// Reads three files written by scripts/week5/: lines.json (every link line + word-list
// labels), reading.json (the 164 read lines) and checks.json (all counts).
// All text from the data goes in via textContent, never innerHTML.
(function () {
  "use strict";
  const CLASSES = ["FEUD", "ALLY", "FAMILY", "ROMANCE", "NONE"];
  const SHOW = { FEUD: "FEUD", ALLY: "ALLY", FAMILY: "FAMILY", ROMANCE: "ROMANCE", NONE: "NOTHING" };
  const KIND_TEXT = {
    both: "both say so",
    false: "word list only (false alarm)",
    missed: "reading only (missed)",
  };
  const COLOR = { both: "var(--c-both)", false: "var(--c-false)", missed: "var(--c-missed)" };
  const SVGNS = "http://www.w3.org/2000/svg";

  let checks, lines, reading, edgeByKey, names;
  let currentSet = "census";
  // Touch has no hover: the first tap on a bar opens its tooltip, a second tap on the
  // same bar sends its lines to the wire. Mouse and keyboard go straight to the wire.
  let tapArmed = null;
  let wireFilter = { type: "all" };

  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  const svg = (tag, attrs) => {
    const e = document.createElementNS(SVGNS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  };
  const has = (labels, c) => (c === "NONE" ? labels.length === 0 : labels.includes(c));
  const fmtLabels = (l) => (l.length ? l.join(" + ") : "NONE");
  const pct = (x) => (x == null ? "–" : Math.round(100 * x) + "%");

  Promise.all(["checks.json", "lines.json", "reading.json"].map((f) =>
    fetch(f).then((r) => { if (!r.ok) throw new Error(f + " " + r.status); return r.json(); })))
    .then(([c, l, r]) => {
      checks = c; lines = l; reading = r; names = l.names;
      edgeByKey = new Map(l.edges.map((e) => [e.s + "->" + e.t, e]));
      reading.forEach((row) => {
        const e = edgeByKey.get(row.s + "->" + row.t);
        row.edge = e;
        row.pred = e.labels;
      });
      setupToggle();
      setupFilters();
      setupMorgue();
      renderAll();
      let rt;
      window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(renderChart, 120); });
    })
    .catch((err) => {
      const chart = document.getElementById("chart");
      chart.textContent = "Could not load the data files (" + err.message + "). Serve the folder over http.";
    });

  function renderAll() { renderChart(); renderTable(); renderWire(); }

  // ---------------------------------------------------------------- figure
  function renderChart() {
    const box = document.getElementById("chart");
    box.textContent = "";
    const data = checks[currentSet];
    const W = Math.max(280, box.clientWidth);
    const subW = 46, valW = 34, plotW = W - subW - valW;
    const barH = 16, gapBars = 5, labH = 24, rowGap = 16, axisH = 26;
    const rowH = labH + barH * 2 + gapBars + rowGap;
    const H = CLASSES.length * rowH + axisH;
    const max = Math.max(...CLASSES.map((c) => Math.max(data[c].said, data[c].real)));
    const step = max > 60 ? 20 : 10;
    const xmax = Math.ceil(max / step) * step;
    const x = (v) => subW + (v / xmax) * plotW;

    const s = svg("svg", { viewBox: `0 0 ${W} ${H + 20}`, width: W, height: H + 20 });
    // gridlines + ticks (hairline, recessive)
    for (let t = 0; t <= xmax; t += step) {
      s.appendChild(svg("line", { class: "grid", x1: x(t), x2: x(t), y1: 0, y2: H - axisH + 4 }));
      const tx = svg("text", { class: "tick", x: x(t), y: H - 6, "text-anchor": "middle" });
      tx.textContent = t;
      s.appendChild(tx);
    }
    const axisLabel = svg("text", { class: "tick", x: subW, y: H + 14 });
    axisLabel.textContent = "number of lines";
    s.appendChild(axisLabel);

    CLASSES.forEach((c, i) => {
      const d = data[c];
      const y0 = i * rowH;
      const lab = svg("text", { class: "cls", x: 0, y: y0 + 19 });
      lab.textContent = SHOW[c];
      s.appendChild(lab);
      const rows = [
        { who: "said", y: y0 + labH, parts: [["both", d.both], ["false", d.false_alarm]], total: d.said },
        { who: "read", y: y0 + labH + barH + gapBars, parts: [["both", d.both], ["missed", d.missed]], total: d.real },
      ];
      rows.forEach((r) => {
        const sub = svg("text", { class: "sub", x: subW - 8, y: r.y + barH - 3, "text-anchor": "end" });
        sub.textContent = r.who;
        s.appendChild(sub);
        let acc = 0;
        const nonzero = r.parts.filter((p) => p[1] > 0);
        r.parts.forEach(([kind, v]) => {
          if (v <= 0) return;
          const isLast = nonzero[nonzero.length - 1][0] === kind;
          const x0 = x(acc) + (acc > 0 ? 2 : 0); // 2px surface gap between segments
          const x1 = x(acc + v);
          acc += v;
          const g = svg("g", { tabindex: 0, role: "button",
            "aria-label": `${SHOW[c]}, ${KIND_TEXT[kind]}: ${v} lines. Show them in the wire.` });
          g.appendChild(segPath(x0, r.y, Math.max(1, x1 - x0), barH, isLast, COLOR[kind]));
          const hit = svg("rect", { class: "hit", x: x0, y: r.y - 4, width: Math.max(8, x1 - x0), height: barH + 8 });
          g.appendChild(hit);
          const tip = { c, kind, v, d };
          g.addEventListener("pointerdown", (ev) => { g.dataset.touch = ev.pointerType === "mouse" ? "" : "1"; });
          g.addEventListener("pointermove", (ev) => { if (ev.pointerType === "mouse") showTip(ev, tip, g); });
          g.addEventListener("pointerleave", (ev) => { if (ev.pointerType === "mouse") hideTip(g); });
          g.addEventListener("focus", (ev) => showTip(ev, tip, g));
          g.addEventListener("blur", () => { hideTip(g); if (tapArmed === g) tapArmed = null; });
          g.addEventListener("click", (ev) => {
            if (g.dataset.touch && tapArmed !== g) { tapArmed = g; showTip(ev, tip, g, true); return; }
            tapArmed = null;
            hideTip(g);
            pickFromChart(c, kind);
          });
          g.addEventListener("keydown", (ev) => {
            if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pickFromChart(c, kind); }
          });
          s.appendChild(g);
        });
        const val = svg("text", { class: "val", x: x(r.total) + 6, y: r.y + barH - 3 });
        val.textContent = r.total;
        s.appendChild(val);
      });
    });
    box.appendChild(s);
  }

  // bar segment: square at the baseline side, 4px rounded data-end on the last segment
  function segPath(x, y, w, h, roundEnd, fill) {
    const r = roundEnd ? Math.min(4, w / 2, h / 2) : 0;
    const d = `M${x},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h - r}` +
      ` Q${x + w},${y + h} ${x + w - r},${y + h} H${x} Z`;
    return svg("path", { class: "seg", d, fill });
  }

  function showTip(ev, t, g, touch) {
    g.classList.add("hover");
    const tip = document.getElementById("tooltip");
    tip.textContent = "";
    tip.appendChild(el("strong", null, t.v + " lines"));
    tip.appendChild(el("span", null, SHOW[t.c] + " · " + KIND_TEXT[t.kind]));
    const prec = t.d.precision == null ? "–" : pct(t.d.precision);
    tip.appendChild(el("span", null, ` · word list right on ${t.d.both} of ${t.d.said} (${prec}). ${touch ? "Tap again" : "Click"} to read them.`));
    tip.hidden = false;
    const host = document.getElementById("figure").getBoundingClientRect();
    let px, py;
    if (ev.clientX != null && ev.type === "pointermove") { px = ev.clientX - host.left; py = ev.clientY - host.top; }
    else { const b = g.getBoundingClientRect(); px = b.right - host.left; py = b.top - host.top; }
    const tw = tip.offsetWidth;
    const left = Math.min(Math.max(0, px + 14), host.width - tw);
    tip.style.left = left + "px";
    tip.style.top = py + 18 + "px";
  }
  function hideTip(g) {
    g.classList.remove("hover");
    document.getElementById("tooltip").hidden = true;
  }

  function renderTable() {
    const t = document.getElementById("scorecard");
    t.textContent = "";
    const d = checks[currentSet];
    const head = el("thead");
    const hr = el("tr");
    ["Relationship", "Word list said", "Reading found", "Both", "Word list right", "Caught"].forEach((h) => hr.appendChild(el("th", null, h)));
    head.appendChild(hr);
    t.appendChild(head);
    const body = el("tbody");
    CLASSES.forEach((c) => {
      const r = d[c];
      const tr = el("tr");
      const ci = r.precision == null ? "" : ` (${Math.round(100 * r.precision_ci[0])}–${Math.round(100 * r.precision_ci[1])}%)`;
      [SHOW[c], r.said, r.real, r.both, pct(r.precision) + ci, pct(r.recall)].forEach((v) => tr.appendChild(el("td", null, String(v))));
      body.appendChild(tr);
    });
    t.appendChild(body);
    const cap = el("caption", null, (currentSet === "census" ? "Spider-Man lines" : "Random other links") + ", n = " + d.n);
    cap.style.textAlign = "left";
    t.prepend(cap);
  }

  // ---------------------------------------------------------------- wire
  function setupToggle() {
    document.querySelectorAll(".toggle button").forEach((b) => b.addEventListener("click", () => {
      currentSet = b.dataset.set;
      document.querySelectorAll(".toggle button").forEach((o) => o.setAttribute("aria-pressed", String(o === b)));
      wireFilter = { type: "all" };
      syncFilterButtons();
      renderAll();
    }));
  }
  function setupFilters() {
    document.querySelectorAll(".filters button").forEach((b) => b.addEventListener("click", () => {
      wireFilter = { type: b.dataset.filter };
      syncFilterButtons();
      renderWire();
    }));
  }
  function syncFilterButtons() {
    document.querySelectorAll(".filters button").forEach((o) =>
      o.setAttribute("aria-pressed", String(wireFilter.type === o.dataset.filter)));
  }
  function pickFromChart(c, kind) {
    wireFilter = { type: "chart", c, kind };
    syncFilterButtons();
    renderWire();
    document.getElementById("wire").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  const same = (a, b) => a.length === b.length && a.every((x) => b.includes(x));
  function passes(row) {
    const f = wireFilter;
    if (f.type === "all") return true;
    if (f.type === "wrong") return !same(row.pred, row.read);
    if (f.type === "falsefeud") return row.pred.includes("FEUD") && !row.read.includes("FEUD");
    if (f.type === "title") return row.note.startsWith("title");
    if (f.type === "reader2") return row.read2 != null && !same(row.read, row.read2);
    if (f.type === "chart") {
      const p = has(row.pred, f.c), r = has(row.read, f.c);
      return f.kind === "both" ? p && r : f.kind === "false" ? p && !r : !p && r;
    }
    return true;
  }

  function renderWire() {
    const list = document.getElementById("wire-list");
    list.textContent = "";
    const rows = reading.filter((r) => r.set === currentSet && passes(r));
    const total = reading.filter((r) => r.set === currentSet).length;
    const what = wireFilter.type === "chart"
      ? `${SHOW[wireFilter.c]} · ${KIND_TEXT[wireFilter.kind]}`
      : (document.querySelector(`.filters button[data-filter="${wireFilter.type}"]`) || {}).textContent || "";
    document.getElementById("wire-status").textContent =
      `${rows.length} of ${total} ${currentSet === "census" ? "Spider-Man" : "random"} lines · filter: ${what}`;
    rows.forEach((r) => list.appendChild(wireRow(r.edge, r)));
  }

  function wireRow(e, r) {
    const li = el("li", "wire-row");
    const btn = el("button");
    btn.type = "button";
    btn.setAttribute("aria-expanded", "false");
    const meta = el("div", "meta");
    if (r) meta.appendChild(el("span", null, "#" + r.id));
    meta.appendChild(el("span", "src", names[e.s]));
    meta.appendChild(el("span", null, "→ " + names[e.t]));
    meta.appendChild(el("span", "tag", "WL: " + fmtLabels(e.labels)));
    if (r) {
      meta.appendChild(el("span", "tag", "READ: " + fmtLabels(r.read)));
      const ok = same(r.pred, r.read);
      meta.appendChild(el("span", "tag " + (ok ? "good" : "bad"), ok ? "WORD LIST RIGHT" : "WORD LIST WRONG"));
    }
    btn.appendChild(meta);

    const left = e.line.slice(0, e.a), key = e.line.slice(e.a, e.b), right = e.line.slice(e.b);
    const kwic = el("div", "kwic");
    const l = el("span", "l");
    l.style.direction = "rtl"; // overflow clips on the far side, keeping the words next to the name
    const lin = el("span", null, left.length > 90 ? "…" + left.slice(-90) : left);
    lin.dir = "ltr";
    lin.style.unicodeBidi = "isolate";
    l.appendChild(lin);
    kwic.appendChild(l);
    kwic.appendChild(el("span", "k", key));
    kwic.appendChild(el("span", "r", right.length > 90 ? right.slice(0, 90) + "…" : right));
    btn.appendChild(kwic);

    const full = el("div", "full");
    full.appendChild(document.createTextNode(left));
    full.appendChild(el("mark", null, key));
    full.appendChild(document.createTextNode(right));
    btn.appendChild(full);

    if (r) {
      const note = el("div", "note");
      note.appendChild(el("span", null, "Reader’s reason: " + (r.note || "–") + ". "));
      if (r.read2) note.appendChild(el("span", null, "Second reader: " + fmtLabels(r.read2) + ". "));
      note.appendChild(el("span", null, "Cue words found: " + (e.cues.length ? e.cues.join(", ") : "none") + "."));
      btn.appendChild(note);
    } else {
      const note = el("div", "note", "Cue words found: " + (e.cues.length ? e.cues.join(", ") : "none") + ".");
      btn.appendChild(note);
    }
    btn.addEventListener("click", () => {
      const open = li.classList.toggle("open");
      btn.setAttribute("aria-expanded", String(open));
    });
    li.appendChild(btn);
    return li;
  }

  // ---------------------------------------------------------------- morgue
  function setupMorgue() {
    const sel = document.getElementById("morgue-select");
    const ids = Object.keys(names).sort((a, b) =>
      (lines.in_degree[b] - lines.in_degree[a]) || names[a].localeCompare(names[b]));
    ids.forEach((id) => {
      const o = el("option", null, `${names[id]} (${lines.in_degree[id]} links in)`);
      o.value = id;
      sel.appendChild(o);
    });
    sel.value = "Hulk";
    sel.addEventListener("change", renderMorgue);
    renderMorgue();
  }
  function renderMorgue() {
    const id = document.getElementById("morgue-select").value;
    const list = document.getElementById("morgue-list");
    list.textContent = "";
    const inn = lines.edges.filter((e) => e.t === id);
    const withLine = inn.filter((e) => e.line);
    const counts = {};
    CLASSES.forEach((c) => { counts[c] = withLine.filter((e) => has(e.labels, c)).length; });
    document.getElementById("morgue-status").textContent =
      `${withLine.length} lines (${inn.length - withLine.length} links without one) · word list says ` +
      CLASSES.map((c) => `${SHOW[c]} ${counts[c]}`).join(" · ");
    withLine.forEach((e) => list.appendChild(wireRow(e, null)));
  }
})();
