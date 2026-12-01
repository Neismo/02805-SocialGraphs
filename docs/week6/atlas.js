/* Week 6 — "Here be Mutants". Draws the chart, the end cards and the survey from
   atlas.json (written by scripts/week6/build_atlas.py) and checks.json (check_atlas.py).
   Nothing here computes a statistic: every number shown is read from those files. */
"use strict";

const INK = "#2b1d0e", INK_SOFT = "#5a4630", RUST = "#8f2d14", SEA = "#2f5f63", PAPER = "#f7eed6";
const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (v, d) => (typeof v === "number" && (d > 0 || !Number.isInteger(v)) ? v.toFixed(d) : v.toLocaleString("en-US")).replace("-", "−");
const get = (root, path) => path.split(".").reduce((o, k) => (o == null ? o : o[k]), root);

Promise.all([
  fetch("atlas.json").then(r => r.json()),
  fetch("checks.json").then(r => r.json()),
]).then(([atlas, checks]) => {
  fillNumbers(atlas, checks);
  endCards(atlas);
  const chart = makeChart(atlas);
  const survey = makeSurvey(atlas);
  let w = 0;
  const redraw = () => {
    const nw = document.getElementById("chart").clientWidth;
    if (nw === w) return;
    w = nw; chart.draw(); survey.draw();
  };
  redraw();
  new ResizeObserver(redraw).observe(document.getElementById("chart"));
});

/* ---------------------------------------------------------------- numbers */
function fillNumbers(atlas, checks) {
  for (const [attr, root] of [["data-n", atlas], ["data-c", checks]]) {
    document.querySelectorAll(`[${attr}]`).forEach(el => {
      const v = get(root, el.getAttribute(attr));
      if (v !== undefined) el.textContent = fmt(v, +(el.dataset.d || 0));
    });
  }
  document.getElementById("nb-ppmi").textContent = atlas.mutant_neighbours.ppmi.slice(0, 5).join(", ");
  document.getElementById("nb-glove").textContent = atlas.mutant_neighbours.glove.slice(0, 5).join(", ");
  document.getElementById("hidden-pull").textContent = atlas.mutant.hidden_pull.slice(0, 6).join(", ");
}

/* a floating label for hover (mouse) and tap (touch); `host` must be position: relative */
function makeTip(host) {
  const el = document.createElement("div");
  el.className = "tip"; el.setAttribute("role", "status"); el.hidden = true;
  host.appendChild(el);
  return {
    show(html, px, py) {                       // px, py: the point in host pixels
      el.innerHTML = html; el.hidden = false;
      const W = host.clientWidth, w = el.offsetWidth, h = el.offsetHeight;
      let left = px + 14, top = py - h - 10;
      if (left + w > W - 4) left = Math.max(4, px - w - 14);
      if (top < 4) top = py + 16;
      el.style.left = `${left}px`; el.style.top = `${top}px`;
    },
    hide() { el.hidden = true; },
  };
}

/* ---------------------------------------------------------------- end cards */
function card(c, sideLabel) {
  const re = new RegExp(`\\b(${c.word})\\b`, "i");
  const q = esc(c.quote || "").replace(re, "<mark>$1</mark>");
  return `<p class="who"><span>${esc(c.name)}</span><span class="z">z = ${fmt(c.z, 2)}</span></p>
    <p class="pulls">pulled ${sideLabel} by <i>${c.pulls.map(esc).join(", ")}</i></p>
    <blockquote>&ldquo;${q}&rdquo;</blockquote>`;
}
function endCards(atlas) {
  const E = atlas.ends;
  const spec = [
    ["born_made", "plus", "Born", "far east"], ["born_made", "minus", "Made", "far west"],
    ["space_street", "plus", "Space", "far north"], ["space_street", "minus", "Street", "far south"],
  ];
  document.getElementById("end-cards").innerHTML = spec.map(([k, side, label, dir]) =>
    `<div class="end"><h4><span>${label}</span><span class="dir">${dir}</span></h4>
     ${E[k][side].map(c => card(c, `toward ${label.toLowerCase()}`)).join("")}</div>`).join("");
  document.getElementById("mirage-cards").innerHTML = [["plus", "Hero"], ["minus", "Villain"]].map(([side, label]) =>
    `<div class="end mirage"><h4><span>${label}</span><span class="dir">mirage</span></h4>
     ${E.hero_villain[side].map(c => card(c, `toward ${label.toLowerCase()}`)).join("")}</div>`).join("");
}

/* ---------------------------------------------------------------- the chart */
function makeChart(atlas) {
  const host = document.getElementById("chart");
  const chars = atlas.characters.slice().sort((a, b) => b.deg - a.deg);   // big dots underneath
  const byName = new Map(chars.map(c => [c.name.toLowerCase(), c]));
  document.getElementById("names").innerHTML = chars.map(c => `<option value="${esc(c.name)}">`).sort().join("");

  // characters always named on the chart: the quoted ends, plus a few landmarks the text mentions
  const ends = new Set();
  for (const k of ["born_made", "space_street"]) for (const s of ["plus", "minus"]) atlas.ends[k][s].forEach(c => ends.add(c.id));
  const mirageEnds = new Set();
  for (const s of ["plus", "minus"]) atlas.ends.hero_villain[s].forEach(c => mirageEnds.add(c.id));
  const landmarks = new Set(["Spider-Man", "Hulk", "Wolverine_(character)", "Storm_(Marvel_Comics)", "Jean_Grey",
    "Phoenix_Force", "Rachel_Summers", "Doctor_Strange", "Luke_Cage", "Deadpool", "Nova_(Richard_Rider)"]);

  const firstEnds = () => new Set((mirage ? ["hero_villain"] : ["born_made", "space_street"])
    .flatMap(k => ["plus", "minus"].map(s => atlas.ends[k][s][0].id)));
  let mirage = false, selected = chars.find(c => c.id === "Storm_(Marvel_Comics)") || chars[0];
  const yv = c => (mirage ? c.m : c.y);

  const svg = d3.select(host).append("svg");
  const defs = svg.append("defs");
  const hatch = defs.append("pattern").attr("id", "hatch").attr("patternUnits", "userSpaceOnUse")
    .attr("width", 9).attr("height", 9).attr("patternTransform", "rotate(45)");
  hatch.append("rect").attr("width", 9).attr("height", 9).attr("fill", "transparent");
  hatch.append("line").attr("x1", 0).attr("y1", 0).attr("x2", 0).attr("y2", 9).attr("stroke", RUST).attr("stroke-width", 1.2).attr("opacity", .35);

  const gFrame = svg.append("g"), gGrid = svg.append("g"), gFog = svg.append("g"), gRose = svg.append("g"),
    gBear = svg.append("g"), gRoute = svg.append("g"), gDots = svg.append("g"), gLab = svg.append("g");
  let bearBoxes = [];                                  // where the bearing names sit, so labels avoid them
  let x, y, r, W, H, plot;

  const tip = makeTip(host);
  svg.on("pointermove", ev => { if (ev.pointerType === "mouse") hoverAt(ev, false); })
    .on("click", ev => hoverAt(ev, true))
    .on("pointerleave", ev => { if (ev.pointerType === "mouse") { showRoute(selected); readout(selected); tip.hide(); } });

  function hoverAt(ev, commit) {
    const [mx, my] = d3.pointer(ev);
    const pts = chars.map(c => [x(c.x), y(yv(c))]);
    const i = d3.Delaunay.from(pts).find(mx, my);
    if (i == null || Math.hypot(pts[i][0] - mx, pts[i][1] - my) > 34) { tip.hide(); return; }
    if (commit) select(chars[i]); else { showRoute(chars[i]); readout(chars[i]); showTip(chars[i]); }
  }
  function select(c) { selected = c; showRoute(c); readout(c); labels(); showTip(c); }
  function showTip(c) {
    const [nY, sY] = mirage ? ["hero", "villain"] : ["space", "street"];
    tip.show(`<b>${esc(c.name)}</b>${c.mutant ? ' <span class="tag">lead: mutant</span>' : ""}
      <table><tr><td>made &harr; born</td><td class="num">z = ${fmt(c.x, 2)}</td></tr>
      <tr><td>${sY} &harr; ${nY}</td><td class="num">z = ${fmt(yv(c), 2)}</td></tr>
      <tr><td class="muted">Wikipedia in-links</td><td class="num muted">${c.deg}</td></tr></table>`, x(c.x), y(yv(c)));
  }

  function draw() {
    W = host.clientWidth;
    const narrow = W < 560;
    H = Math.round(Math.max(420, Math.min(680, W * (narrow ? 1.3 : .74))));
    const m = narrow ? 22 : 30;                       // frame band
    plot = { l: m + 6, r: W - m - 6, t: m + 6, b: H - m - 6 };
    svg.attr("viewBox", `0 0 ${W} ${H}`).attr("width", W).attr("height", H);
    const xs = chars.map(c => c.x), ys = chars.map(yv);
    x = d3.scaleLinear().domain([d3.min(xs) - .45, d3.max(xs) + .45]).range([plot.l, plot.r]);
    y = d3.scaleLinear().domain([d3.min(ys) - .5, d3.max(ys) + .5]).range([plot.b, plot.t]);
    r = d3.scaleSqrt().domain([0, d3.max(chars, c => c.deg)]).range([narrow ? 2.2 : 2.8, narrow ? 7.5 : 10]);
    frame(m); grid(); rose(narrow); bearings(narrow); fog();
    gDots.selectAll("circle").data(chars, c => c.id).join("circle")
      .attr("class", "dot")
      .attr("r", c => r(c.deg))
      .attr("fill", c => (c.mutant ? "rgba(143,45,20,.25)" : INK_SOFT))
      .attr("fill-opacity", c => (c.mutant ? 1 : .5))
      .attr("stroke", c => (c.mutant ? RUST : INK))
      .attr("stroke-width", c => (c.mutant ? 1.8 : .7))
      .attr("cx", c => x(c.x)).attr("cy", c => y(yv(c)));
    labels(); showRoute(selected); readout(selected); tip.hide();
  }

  function frame(m) {
    gFrame.selectAll("*").remove();
    gFrame.append("rect").attr("x", 1).attr("y", 1).attr("width", W - 2).attr("height", H - 2).attr("fill", "#f3e6c6").attr("stroke", INK).attr("stroke-width", 1.5);
    gFrame.append("rect").attr("x", plot.l).attr("y", plot.t).attr("width", plot.r - plot.l).attr("height", plot.b - plot.t).attr("fill", PAPER).attr("stroke", INK);
    // the graduated border: one black/white segment per standard deviation
    const band = 7, o = m - band;
    const segX = d3.range(Math.ceil(x.domain()[0]), Math.floor(x.domain()[1]) + 1);
    const segY = d3.range(Math.ceil(y.domain()[0]), Math.floor(y.domain()[1]) + 1);
    for (const [k, v] of segX.slice(0, -1).entries()) {
      for (const yy of [o, H - o - band]) {
        gFrame.append("rect").attr("x", x(v)).attr("y", yy).attr("width", x(v + 1) - x(v)).attr("height", band)
          .attr("fill", k % 2 ? PAPER : INK).attr("stroke", INK).attr("stroke-width", .6);
      }
    }
    for (const [k, v] of segY.slice(0, -1).entries()) {
      for (const xx of [o, W - o - band]) {
        gFrame.append("rect").attr("x", xx).attr("y", y(v + 1)).attr("width", band).attr("height", y(v) - y(v + 1))
          .attr("fill", k % 2 ? PAPER : INK).attr("stroke", INK).attr("stroke-width", .6);
      }
    }
    gFrame.append("rect").attr("x", o).attr("y", o).attr("width", W - 2 * o).attr("height", H - 2 * o).attr("fill", "none").attr("stroke", INK).attr("stroke-width", .8);
    // tick numbers on the outer margin
    segX.forEach(v => gFrame.append("text").attr("class", "tick").attr("x", x(v)).attr("y", o - 3).attr("text-anchor", "middle").text(Math.abs(v) + (v > 0 ? "E" : v < 0 ? "W" : "")));
    segY.forEach(v => gFrame.append("text").attr("class", "tick").attr("x", o - 2).attr("y", y(v) + 4).attr("text-anchor", "end").text(Math.abs(v) + (m < 30 ? "" : v > 0 ? "N" : v < 0 ? "S" : "")));
  }

  function grid() {
    gGrid.selectAll("*").remove();
    const [x0, x1] = x.domain(), [y0, y1] = y.domain();
    for (let v = Math.ceil(x0); v <= x1; v++)
      gGrid.append("line").attr("x1", x(v)).attr("x2", x(v)).attr("y1", plot.t).attr("y2", plot.b)
        .attr("stroke", v === 0 ? INK : "#b9a47a").attr("stroke-width", v === 0 ? 1 : .7).attr("stroke-dasharray", v === 0 ? null : "1 4");
    for (let v = Math.ceil(y0); v <= y1; v++)
      gGrid.append("line").attr("y1", y(v)).attr("y2", y(v)).attr("x1", plot.l).attr("x2", plot.r)
        .attr("stroke", v === 0 ? INK : "#b9a47a").attr("stroke-width", v === 0 ? 1 : .7).attr("stroke-dasharray", v === 0 ? null : "1 4");
  }

  function rose(narrow) {
    gRose.selectAll("*").remove();
    const R = narrow ? 30 : 46, cx = plot.l + R + 14, cy = plot.t + R + 16;
    const g = gRose.append("g").attr("transform", `translate(${cx},${cy})`).attr("opacity", .9);
    g.append("circle").attr("r", R * .78).attr("fill", "none").attr("stroke", INK).attr("stroke-width", .7);
    g.append("circle").attr("r", R * .7).attr("fill", "none").attr("stroke", INK).attr("stroke-width", .4).attr("stroke-dasharray", "1 2");
    const point = (ang, len, wid, dark) => {
      const a = ang * Math.PI / 180, p = [Math.sin(a) * len, -Math.cos(a) * len];
      const l = [Math.sin(a - Math.PI / 2) * wid, -Math.cos(a - Math.PI / 2) * wid];
      const rr = [Math.sin(a + Math.PI / 2) * wid, -Math.cos(a + Math.PI / 2) * wid];
      g.append("path").attr("d", `M0,0L${l}L${p}Z`).attr("fill", dark ? INK : PAPER).attr("stroke", INK).attr("stroke-width", .6);
      g.append("path").attr("d", `M0,0L${rr}L${p}Z`).attr("fill", dark ? PAPER : INK).attr("stroke", INK).attr("stroke-width", .6);
    };
    [45, 135, 225, 315].forEach(a => point(a, R * .55, R * .1, false));
    [0, 90, 180, 270].forEach(a => point(a, R, R * .14, true));
    g.append("circle").attr("r", 2.5).attr("fill", RUST);
    const lab = [["N", 0, -R - 5], ["S", 0, R + 13], ["E", R + 9, 4], ["W", -R - 9, 4]];
    lab.forEach(([t, lx, ly]) => g.append("text").attr("x", lx).attr("y", ly).attr("text-anchor", "middle").attr("class", "bearing small").text(t));
  }

  function bearings(narrow) {
    gBear.selectAll("*").remove();
    bearBoxes = [];
    const t = (s, px, py, anchor, cls = "bearing") => {
      const el = gBear.append("text").attr("class", cls).attr("x", px).attr("y", py)
        .attr("text-anchor", anchor).attr("paint-order", "stroke").attr("stroke", PAPER).attr("stroke-width", 4).text(s);
      if (narrow) el.style("font-size", "12px").style("letter-spacing", ".03em");   // three names share the bottom row
      const b = el.node().getBBox();
      bearBoxes.push([b.x - 2, b.y - 1, b.x + b.width + 2, b.y + b.height + 1]);
    };
    // on a phone the east-west names go to the bottom corners, away from the crowded equator
    const ewY = narrow ? plot.b - 8 : y(0) - 7;
    t("← MADE", plot.l + 6, ewY, "start");
    t("BORN →", plot.r - 6, ewY, "end");
    t(mirage ? "↑ HERO" : "↑ SPACE", x(0) + 6, plot.t + 16, "start");
    t(mirage ? "↓ VILLAIN" : "↓ STREET", x(0) + 6, plot.b - 8, "start");
    if (!narrow) {
      t("serum · radiation · formula", plot.l + 6, y(0) + 16, "start", "bearing small");
      t("mutant · genetic · inherited", plot.r - 6, y(0) + 16, "end", "bearing small");
    }
  }

  function fog() {
    gFog.selectAll("*").remove();
    if (!mirage) return;
    gFog.append("rect").attr("x", plot.l).attr("y", plot.t).attr("width", plot.r - plot.l).attr("height", plot.b - plot.t).attr("fill", "url(#hatch)");
    gFog.append("text").attr("class", "monsters").attr("x", (plot.l + plot.r) / 2).attr("y", plot.t + (plot.b - plot.t) * .3)
      .attr("text-anchor", "middle").style("font-size", W < 560 ? "20px" : "30px").text("HERE BE MONSTERS");
  }

  function labels() {
    const narrow = W < 560;
    // on a phone only the furthest character in each direction is named, plus the selected one
    const named = narrow ? firstEnds() : (mirage ? mirageEnds : ends);
    const set = chars.filter(c => c === selected || named.has(c.id) || (!narrow && !mirage && landmarks.has(c.id)));
    const fs = narrow ? 12 : 13;
    const placed = bearBoxes.slice();
    const items = set.map(c => {
      const px = x(c.x), py = y(yv(c)), name = c.name.replace(/ \(.*\)$/, "");
      const wdt = name.length * fs * .5 + 6;
      const left = px + wdt + r(c.deg) + 4 > plot.r;
      return { c, name, wdt, left, x: left ? px - r(c.deg) - 3 : px + r(c.deg) + 3, y: py + 4 };
    }).sort((a, b) => (a.c === selected ? -1 : b.c === selected ? 1 : a.y - b.y));
    for (const it of items) {                       // nudge down until no overlap with placed labels
      const box = () => [it.left ? it.x - it.wdt : it.x, it.y - fs, it.left ? it.x : it.x + it.wdt, it.y + 2];
      const hitAt = () => { const b = box(); return placed.find(p => b[0] < p[2] && b[2] > p[0] && b[1] < p[3] && b[3] > p[1]); };
      const y0 = it.y;
      for (let k = 0, hit; k < 12 && (hit = hitAt()); k++) it.y = hit[3] + fs;
      if (it.y > plot.b - 4) {                       // ran off the bottom: try upward instead
        it.y = y0;
        for (let k = 0, hit; k < 12 && (hit = hitAt()); k++) it.y = hit[1] - 3;
      }
      placed.push(box());
    }
    gLab.selectAll("text").data(items, d => d.c.id).join("text")
      .attr("class", d => "chart-label" + (d.c === selected ? " sel" : ""))
      .attr("text-anchor", d => (d.left ? "end" : "start"))
      .attr("x", d => d.x).attr("y", d => d.y).text(d => d.name);
  }

  function showRoute(c) {
    gRoute.selectAll("*").remove();
    if (!c) return;
    const cx = x(c.x), cy = y(yv(c));
    gRoute.append("path").attr("d", `M${x(0)},${y(0)}H${cx}V${cy}`).attr("fill", "none")
      .attr("stroke", RUST).attr("stroke-width", 2).attr("stroke-dasharray", "2 5").attr("stroke-linecap", "round");
    gRoute.append("path").attr("d", `M${x(0) - 5},${y(0) - 5}l10,10m0,-10l-10,10`).attr("stroke", RUST).attr("stroke-width", 2);
    gRoute.append("circle").attr("cx", cx).attr("cy", cy).attr("r", r(c.deg) + 4).attr("fill", "none").attr("stroke", RUST).attr("stroke-width", 2);
  }

  function readout(c) {
    const ew = c.x >= 0 ? "E" : "W", ns = yv(c) >= 0 ? "N" : "S";
    const pullY = mirage ? c.pm : c.py, [nY, sY] = mirage ? ["hero", "villain"] : ["space", "street"];
    const words = ws => (ws.length ? ws.map(esc).join(", ") : "—");
    document.getElementById("readout").innerHTML = `
      <div><span class="k">${c.mutant ? "lead calls them a mutant" : "character"}</span>
        <span class="name">${esc(c.name)}</span><br>
        <span class="coord">${fmt(Math.abs(c.x), 2)} ${ew} &middot; ${fmt(Math.abs(yv(c)), 2)} ${ns}</span>
        <br><span class="k" style="margin-top:6px">top TF-IDF words</span><span class="w">${words(c.words)}</span></div>
      <div><span class="k">east&ndash;west pull</span>toward born: <span class="w">${words(c.px[0])}</span><br>toward made: <span class="w">${words(c.px[1])}</span></div>
      <div><span class="k">north&ndash;south pull</span>toward ${nY}: <span class="w">${words(pullY[0])}</span><br>toward ${sY}: <span class="w">${words(pullY[1])}</span></div>`;
  }

  // controls
  const find = document.getElementById("find");
  find.addEventListener("input", () => {
    const q = find.value.trim().toLowerCase();
    if (!q) return;
    const c = byName.get(q) || chars.find(d => d.name.toLowerCase().startsWith(q));
    if (c) select(c);
  });
  const bReal = document.getElementById("bear-real"), bMir = document.getElementById("bear-mirage");
  const setMirage = on => {
    mirage = on;
    bReal.setAttribute("aria-pressed", String(!on)); bMir.setAttribute("aria-pressed", String(on));
    const ys = chars.map(yv);
    y.domain([d3.min(ys) - .5, d3.max(ys) + .5]);
    const narrow = W < 560;
    frame(narrow ? 22 : 30); grid(); rose(narrow); bearings(narrow); fog();
    gDots.selectAll("circle").transition().duration(650).attr("cy", c => y(yv(c)));
    gRoute.selectAll("*").remove(); gLab.selectAll("*").remove(); tip.hide();
    setTimeout(() => { labels(); showRoute(selected); readout(selected); }, 660);
  };
  bReal.addEventListener("click", () => setMirage(false));
  bMir.addEventListener("click", () => setMirage(true));

  return { draw };
}

/* ---------------------------------------------------------------- the survey */
function makeSurvey(atlas) {
  const host = document.getElementById("survey");
  const keys = Object.keys(atlas.axes).sort((a, b) => atlas.axes[b].split_half - atlas.axes[a].split_half);
  const svg = d3.select(host).append("svg");
  const charted = new Set(["born_made", "space_street"]);
  const tip = makeTip(host);
  let picked = null;                                  // bearing tapped / clicked (stays highlighted)
  let rowY = () => 0;                                 // y of a row's centre in host pixels (set in draw)

  function details(k) {
    const a = atlas.axes[k], n = atlas.null;
    const dropped = Object.entries(a.dropped).map(([w, why]) => `${esc(w)} (${esc(why)})`).join(", ");
    return `<b>${esc(a.minus)} &harr; ${esc(a.plus)}</b>${charted.has(k) ? ' <span class="tag">charted</span>' : ""}
      <span class="words"><i>${esc(a.plus)}:</i> ${a.plus_words.map(esc).join(", ")}</span>
      <span class="words"><i>${esc(a.minus)}:</i> ${a.minus_words.map(esc).join(", ")}</span>
      ${dropped ? `<span class="words muted">dropped: ${dropped}</span>` : ""}
      <table>
        <tr><td>halves agree (median &rho;)</td><td class="num">${fmt(a.split_half, 3)}</td></tr>
        <tr><td class="muted">5th&ndash;95th pct of splits</td><td class="num muted">${fmt(a.split_half_lo, 2)} to ${fmt(a.split_half_hi, 2)}</td></tr>
        <tr><td class="muted">random words, 95th pct</td><td class="num muted">${fmt(n.split_half[2], 3)}</td></tr>
        <tr><td>&hellip; with pole words hidden</td><td class="num">${fmt(a.split_half_hidden, 3)}</td></tr>
        <tr><td class="muted">random words, 95th pct</td><td class="num muted">${fmt(n.split_half_hidden[2], 3)}</td></tr>
        <tr><td>agrees with GloVe (&rho;)</td><td class="num">${fmt(a.glove_agreement, 3)}</td></tr>
        <tr><td class="muted">random words, 95th pct</td><td class="num muted">${fmt(n.agreement[2], 3)}</td></tr>
        <tr><td>GloVe's own halves agree</td><td class="num">${fmt(a.glove_split_half, 3)}</td></tr>
      </table>
      <span class="muted">${a.verdict === "charted" ? "clears" : "inside"} the split band; ${a.glove_confirms ? "clears" : "inside"} the GloVe band</span>`;
  }
  function focus(k, sticky) {
    if (sticky) picked = picked === k ? null : k;
    const on = sticky ? picked : (k || picked);     // hover shows a row; leaving falls back to the tapped one
    svg.selectAll(".row-hl").attr("opacity", d => (d === on || d === picked ? 1 : 0));
    if (on) tip.show(details(on), Math.min(host.clientWidth * .45, 200), rowY(on)); else tip.hide();
  }

  function draw() {
    svg.selectAll("*").remove(); tip.hide();
    const W = host.clientWidth, narrow = W < 640;
    const rowH = 32, top = 46, labW = narrow ? 112 : 150, gap = 34;
    const panelW = narrow ? W - labW - 16 : (W - labW - gap - 16) / 2;
    const panels = [
      { title: "halves of the word list agree", dom: [-0.4, 1], band: atlas.null.split_half, v: a => a.split_half,
        lo: a => a.split_half_lo, hi: a => a.split_half_hi, pass: a => a.verdict === "charted", bandLabel: "sea of noise" },
      { title: "agrees with GloVe", dom: [-0.4, 1], band: atlas.null.agreement, v: a => a.glove_agreement,
        pass: a => a.glove_confirms, bandLabel: "random words" },
    ];
    const blockH = top + keys.length * rowH + 30;
    const H = narrow ? blockH * 2 + 10 : blockH;
    svg.attr("viewBox", `0 0 ${W} ${H}`).attr("width", W).attr("height", H);
    rowY = k => top + keys.indexOf(k) * rowH + rowH / 2;
    // one highlight band per row (spanning both panels; on a phone, both stacked copies)
    const bands = narrow ? [0, blockH + 10] : [0];
    bands.forEach(oy => svg.append("g").selectAll("rect").data(keys).join("rect").attr("class", "row-hl")
      .attr("x", 2).attr("width", W - 4).attr("y", (k, i) => oy + top + i * rowH + 2).attr("height", rowH - 4)
      .attr("fill", "rgba(143,45,20,.10)").attr("stroke", RUST).attr("stroke-width", .8)
      .attr("opacity", k => (k === picked ? 1 : 0)));
    panels.forEach((P, pi) => {
      const ox = narrow ? labW : labW + pi * (panelW + gap), oy = narrow ? pi * (blockH + 10) : 0;
      const g = svg.append("g").attr("transform", `translate(0,${oy})`);
      const xs = d3.scaleLinear().domain(P.dom).range([ox + 6, ox + panelW - 6]);
      const y = i => top + i * rowH + rowH / 2;
      g.append("text").attr("class", "panel-title").attr("x", narrow ? W / 2 : ox + panelW / 2).attr("y", 16).attr("text-anchor", "middle").text(P.title + " (ρ)");
      // the null band
      g.append("rect").attr("x", xs(P.band[0])).attr("width", xs(P.band[2]) - xs(P.band[0]))
        .attr("y", top - 6).attr("height", keys.length * rowH + 12).attr("fill", "rgba(47,95,99,.14)")
        .attr("stroke", SEA).attr("stroke-dasharray", "3 3").attr("stroke-width", .8);
      g.append("text").attr("class", "band-label").attr("x", (xs(P.band[0]) + xs(P.band[2])) / 2).attr("y", top - 10)
        .attr("text-anchor", "middle").text(P.bandLabel);
      // axis
      const ticks = [-0.25, 0, 0.25, 0.5, 0.75, 1];
      ticks.forEach(t => {
        g.append("line").attr("x1", xs(t)).attr("x2", xs(t)).attr("y1", top - 6).attr("y2", top + keys.length * rowH + 6)
          .attr("stroke", t === 0 ? INK : "#b9a47a").attr("stroke-width", t === 0 ? .8 : .6).attr("stroke-dasharray", t === 0 ? null : "1 3");
        g.append("text").attr("class", "tick").attr("x", xs(t)).attr("y", top + keys.length * rowH + 22).attr("text-anchor", "middle").text(fmt(t, 2));
      });
      keys.forEach((k, i) => {
        const a = atlas.axes[k], v = P.v(a), yy = y(i);
        if (pi === 0 || narrow)
          g.append("text").attr("class", "row-label" + (a.verdict === "mirage" ? " mirage" : "")).attr("x", labW - 10).attr("y", yy + 5)
            .attr("text-anchor", "end").attr("font-weight", charted.has(k) ? 600 : 400).style("font-size", narrow ? "14px" : null)
            .text(`${a.minus} ↔ ${a.plus}`);
        if (P.lo) g.append("line").attr("x1", xs(P.lo(a))).attr("x2", xs(P.hi(a))).attr("y1", yy).attr("y2", yy).attr("stroke", INK).attr("stroke-width", 1.4);
        g.append("circle").attr("cx", xs(v)).attr("cy", yy).attr("r", 6)
          .attr("fill", P.pass(a) ? (charted.has(k) ? RUST : INK) : PAPER).attr("stroke", charted.has(k) ? RUST : INK).attr("stroke-width", 1.6);
        g.append("text").attr("class", "tick").attr("x", Math.min(xs(P.hi ? P.hi(a) : v) + 9, ox + panelW + 4)).attr("y", yy + 4).text(fmt(v, 2));
      });
    });
    // hit areas: a whole row (label + both panels) answers hover and tap
    const hitBands = narrow ? [0, blockH + 10] : [0];
    hitBands.forEach(oy => svg.append("g").selectAll("rect").data(keys).join("rect")
      .attr("x", 0).attr("width", W).attr("y", (k, i) => oy + top + i * rowH).attr("height", rowH)
      .attr("fill", "transparent").style("cursor", "pointer")
      .on("pointerenter", (ev, k) => { if (ev.pointerType === "mouse") { rowY = kk => oy + top + keys.indexOf(kk) * rowH + rowH / 2; focus(k, false); } })
      .on("pointerleave", ev => { if (ev.pointerType === "mouse") focus(null, false); })
      .on("click", (ev, k) => { rowY = kk => oy + top + keys.indexOf(kk) * rowH + rowH / 2; focus(k, true); }));
    if (picked) focus(picked, false);
  }
  return { draw };
}
