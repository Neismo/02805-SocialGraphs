/* The Null Model Casino — week 2 go-nuts.
   Every number on this page is read from data/casino.json and data/checks.json, which
   scripts/week2/null_casino.py and scripts/week2/check_casino.py write. Nothing here is
   computed from the network; this file only formats, draws and deals. */

"use strict";

/* ------------------------------------------------------------------ formatting */
const minus = (s) => s.replace(/^-/, "−");
const WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
const FMT = {
  pct0: (v) => `${(100 * v).toFixed(0)}%`,
  pct1: (v) => `${(100 * v).toFixed(1)}%`,
  pct2: (v) => `${(100 * v).toFixed(2)}%`,
  f1: (v) => minus(v.toFixed(1)),
  f2: (v) => minus(v.toFixed(2)),
  f3: (v) => minus(v.toFixed(3)),
  f4: (v) => minus(v.toFixed(4)),
  s3: (v) => (v > 0 ? "+" : "") + minus(v.toFixed(3)),
  int: (v) => Math.round(v).toLocaleString("en-US"),
  z: (v) => (v === null || v === undefined ? "n/a"
    : (v > 0 ? "+" : "") + minus(v.toFixed(Math.abs(v) < 0.05 ? 2 : 1))),
  p: (v) => v.toFixed(3),
  sci: (v) => (v === 0 ? "0" : v.toExponential(0)),
  raw: (v) => String(v),
  word: (v) => WORDS[v] ?? Math.round(v).toLocaleString("en-US"),   // 3 -> "three"
  Word: (v) => { const w = FMT.word(v); return w[0].toUpperCase() + w.slice(1); },
};

/* How each property is shown. `fmt` formats real/house values; `sd` the spread. */
const CARDS = [
  { id: "reciprocity", rank: "A", suit: "♠", red: false, fmt: "pct1", sd: "pct1",
    title: "Reciprocity", ask: "When A’s page links to B’s, does B’s page link back?",
    deck: "directed deck · in- and out-degrees kept", short: "Reciprocity" },
  { id: "isolates", rank: "K", suit: "♥", red: true, fmt: "int", sd: "f1",
    title: "Loners", ask: "Characters with no link in either direction.",
    deck: "undirected deck · degrees kept", short: "Loners (isolates)" },
  { id: "clustering", rank: "Q", suit: "♦", red: true, fmt: "f3", sd: "f3",
    title: "Clustering", ask: "Pick a hero and two of their links: how often are those two linked?",
    deck: "undirected deck · degrees kept", short: "Clustering C" },
  { id: "friend_degree", rank: "J", suit: "♣", red: false, fmt: "f1", sd: "f2",
    title: "Friendship paradox", ask: "Average links of a random friend of a random hero (the hero averages {n.mean_degree_linked|f1}).",
    deck: "undirected deck · degrees kept", short: "Friend’s degree" },
  { id: "stranded", rank: "10", suit: "♠", red: false, fmt: "int", sd: "f2", meanFmt: "f2",
    title: "Stranded crews", ask: "Characters who have links but are cut off from the main network.",
    deck: "undirected deck · degrees kept", short: "Stranded" },
  { id: "hub_share", rank: "9", suit: "♥", red: true, fmt: "pct1", sd: "pct1",
    title: "Hub share", ask: "Share of all links that touch the biggest hub, {n.hub}.",
    deck: "undirected deck · degrees kept", short: "Hub share" },
  { id: "assortativity", rank: "8", suit: "♦", red: true, fmt: "f3", sd: "f3",
    title: "Hubs with hubs?", ask: "Degree assortativity r: below 0 means hubs link to small characters.",
    deck: "undirected deck · degrees kept", short: "Assortativity r" },
  { id: "distance", rank: "7", suit: "♣", red: false, fmt: "f2", sd: "f3",
    title: "Small world", ask: "Average number of hops between two characters in the giant component.",
    deck: "undirected deck · degrees kept", short: "Mean distance" },
];

let DATA = null, CHECKS = null, P = {};

/* What each card says once it is turned over (templates filled from the JSON). */
const WHY = {
  reciprocity: "The house returns {p.reciprocity.null_mean|pct1} of links, and its best deck in {m.n_shuffles|int} managed {p.reciprocity.null_max|pct1}. The hubs buy a little reciprocity on their own (the hub-free ER table deals {p.reciprocity.er_mean|pct1}); the rest is pairs of articles that really do point at each other.",
  isolates: "Locked by the rules. A character with no links has nothing to swap, so every deck deals exactly {p.isolates.real|int} loners. It survives for free and says nothing about wiring. The ER table, which keeps only n and m, deals {p.isolates.er_mean|f2}.",
  clustering: "Hubs alone deal C = {p.clustering.null_mean|f3}, about {r.clustering|pct0} of Marvel’s value, far above the ER table’s {p.clustering.er_mean|f3}. The rest of the triangles come from who links to whom.",
  friend_degree: "Survives, almost to the decimal: the house deals {p.friend_degree.null_mean|f1} ± {p.friend_degree.null_sd|f1}. A random friend is a degree-biased sample, and the degree sequence is exactly what the shuffle keeps. Without hubs (ER table) the friend has {p.friend_degree.er_mean|f1}.",
  stranded: "One team that links only to itself. The house strands {p.stranded.null_mean|f2} characters on average, at most {p.stranded.null_max|int}: shuffling deals the crew’s links into the main network (ER table: {p.stranded.er_mean|f2}). Read the p, not the z: a pile this lopsided is not a bell curve.",
  hub_share: "Locked by the rules: {n.hub} keeps all {n.hub_degree|int} links in every deck, so the share cannot move. This card is our deck check seen from outside. The ER table’s biggest hub holds {p.hub_share.er_mean|pct1}.",
  assortativity: "Close call, backwards. Marvel looks hub-avoiding, but the house is more so ({p.assortativity.null_mean|f3} ± {p.assortativity.null_sd|f3}): without double links, a hub can link to each other hub only once, so much of its stack lands on small characters. Marvel’s hubs link to each other slightly more than chance. The hub-free ER table: {p.assortativity.er_mean|f3}.",
  distance: "Close call, backwards. Short paths survive: the house is a small world too, {p.distance.null_mean|f2} ± {p.distance.null_sd|f3} hops. Marvel’s paths are slightly longer, perhaps because links spent closing triangles are not shortcuts. Without hubs (ER table) paths are longer still: {p.distance.er_mean|f2}.",
};

/* A "dies" verdict that would not survive a Bonferroni split of the 2.5% rule over the
   live (not locked) properties is labelled a close call. */
function isCloseCall(prop) {
  const live = DATA.properties.filter((q) => q.verdict !== "fixed").length;
  return prop.verdict === "dies" && prop.p > DATA.meta.alpha_one_sided / live;
}

/* Plain arithmetic and counts on script outputs, so the prose never types a number itself. */
const DERIVED = {
  hub_pairs: () => DATA.network.hub_degree * (DATA.network.hub_degree - 1) / 2,   // k(k-1)/2
  nx3_gap_se: () => {  // (networkx 3-swap mean - our mean) / standard error of the difference
    const a = CHECKS.second_road.nx_3edge_swap_reciprocity, b = P.reciprocity;
    return (a.mean - b.null_mean) / Math.sqrt(a.sd ** 2 / a.n + b.null_sd ** 2 / b.null.length);
  },
  directed_seed0: () => DATA.meta.seed + DATA.meta.directed_seed_offset,       // seed of directed deck 0
  alpha_decks: () => DATA.meta.alpha_one_sided * DATA.meta.n_shuffles,         // 25 decks
  middle: () => 1 - 2 * DATA.meta.alpha_one_sided,                             // the middle 95%
  n_plus_1: () => DATA.meta.n_shuffles + 1,
  n_props: () => DATA.properties.length,
  n_undirected: () => DATA.properties.filter((q) => q.deck === "undirected").length,
  n_fixed: () => DATA.properties.filter((q) => q.verdict === "fixed").length,
  n_live: () => DATA.properties.filter((q) => q.verdict !== "fixed").length,
  n_survive: () => DATA.properties.filter((q) => q.verdict === "survives").length,
  n_close: () => DATA.properties.filter(isCloseCall).length,
  n_dies_clear: () => DATA.properties.filter((q) => q.verdict === "dies" && !isCloseCall(q)).length,
  bonferroni: () => DATA.meta.alpha_one_sided / DERIVED.n_live(),
};

/* resolve "p.clustering.real", "n.hub", "m.seed", "dc.of", "c.second_road.config_clustering.mean".
   Two derived roots: "r.<id>" = house mean / real value, "x.<name>" = DERIVED[name](). */
function lookup(path) {
  const [root, ...rest] = path.split(".");
  if (root === "r") return P[rest[0]].null_mean / P[rest[0]].real;
  if (root === "x") return DERIVED[rest[0]]?.();
  let o = { p: P, n: DATA.network, m: DATA.meta, dc: DATA.deck_checks, c: CHECKS }[root];
  for (const k of rest) {
    if (o === undefined || o === null) return undefined;
    o = Array.isArray(o) && /^\d+$/.test(k) ? o[+k] : o[k];
  }
  return o;
}
function fmtValue(path, f) {
  const v = lookup(path);
  if (v === undefined) { console.warn("missing value", path); return "?"; }
  if (Array.isArray(v)) return v.join(", ");
  return FMT[f || "raw"](v);
}
/* "{p.x.real|f3}" templates, used for strings built in JS */
const T = (s) => s.replace(/\{([^}|]+)\|?([^}]*)\}/g, (_, path, f) => fmtValue(path, f || "raw"));

function bindAll(root = document) {
  root.querySelectorAll("[data-v]").forEach((el) => {
    el.textContent = fmtValue(el.dataset.v, el.dataset.f);
  });
}

/* ------------------------------------------------------------------ histogram */
const SVGNS = "http://www.w3.org/2000/svg";
function el(tag, attrs = {}, text) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text !== undefined) e.textContent = text;
  return e;
}
function niceTicks(lo, hi, count) {
  const span = hi - lo || 1;
  const step0 = span / count, mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((s) => s * mag).find((s) => s >= step0);
  const out = [];
  for (let t = Math.ceil(lo / step) * step; t <= hi + 1e-12; t += step) out.push(+t.toFixed(10));
  return out;
}

/* The shuffle-test figure the course draws: the house's 1,000 deals as a histogram,
   the real network as a vertical line. */
function histogram(prop, card) {
  const W = 300, H = 150, m = { l: 34, r: 12, t: 22, b: 30 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const xs = prop.null, real = prop.real;
  const isInt = card.fmt === "int";
  let lo = Math.min(real, prop.null_min), hi = Math.max(real, prop.null_max);
  if (hi - lo < 1e-12) { lo -= isInt ? 2 : Math.abs(lo) * 0.2 || 1; hi += isInt ? 2 : Math.abs(hi) * 0.2 || 1; }
  const pad = (hi - lo) * 0.08;
  lo -= pad; hi += pad;
  if (isInt) { lo = Math.floor(lo); hi = Math.ceil(hi); }
  const X = (v) => m.l + ((v - lo) / (hi - lo)) * iw;

  // bins: integers get one bin per value; continuous quantities get 30 bins over the
  // house's own range, so a tight null is still a visible shape, not one spike
  let bins;
  if (isInt) {
    const counts = new Map();
    xs.forEach((v) => counts.set(v, (counts.get(v) || 0) + 1));
    bins = [...counts].map(([v, c]) => ({ x0: v - 0.4, x1: v + 0.4, c }));
  } else {
    const a = prop.null_min, b = prop.null_max, nb = 30, w = (b - a) / nb || 1;
    const c = new Array(nb).fill(0);
    xs.forEach((v) => c[Math.min(nb - 1, Math.floor((v - a) / w))]++);
    bins = c.map((n, i) => ({ x0: a + i * w, x1: a + (i + 1) * w, c: n })).filter((b2) => b2.c > 0);
    if (b === a) bins = [{ x0: a - (hi - lo) * 0.01, x1: a + (hi - lo) * 0.01, c: xs.length }];
  }
  const cmax = Math.max(...bins.map((b2) => b2.c));
  const Y = (c) => m.t + ih - (c / cmax) * ih;

  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "hist", role: "img",
    "aria-label": `${card.title}: histogram of ${xs.length} shuffled values; real value ${FMT[card.fmt](real)}` });
  // recessive axis
  svg.append(el("line", { x1: m.l, x2: W - m.r, y1: m.t + ih, y2: m.t + ih, stroke: "#a69f8c", "stroke-width": 1 }));
  const ticks = isInt ? niceTicks(lo, hi, 4).filter(Number.isInteger) : niceTicks(lo, hi, 4);
  ticks.forEach((t) => {
    svg.append(el("line", { x1: X(t), x2: X(t), y1: m.t + ih, y2: m.t + ih + 4, stroke: "#a69f8c" }));
    const lab = card.fmt.startsWith("pct") ? `${+(100 * t).toFixed(1)}%` : minus(String(+t.toFixed(3)));
    svg.append(el("text", { x: X(t), y: m.t + ih + 17, "text-anchor": "middle" }, lab));
  });
  svg.append(el("text", { x: m.l - 6, y: m.t + 4, "text-anchor": "end" }, String(cmax)));
  svg.append(el("text", { x: m.l - 6, y: m.t + ih, "text-anchor": "end" }, "0"));
  // bars, 4px-rounded tops would be nice but bars can be 1px wide: plain rects
  bins.forEach((b2) => {
    const x0 = X(b2.x0), x1 = X(b2.x1);
    svg.append(el("rect", { x: x0 + 0.5, width: Math.max(1.5, x1 - x0 - 1), y: Y(b2.c), height: m.t + ih - Y(b2.c),
      fill: "var(--bar)", rx: 1 }));
  });
  // real value
  const xr = X(real);
  svg.append(el("line", { x1: xr, x2: xr, y1: m.t - 6, y2: m.t + ih, stroke: "var(--real)", "stroke-width": 2.5 }));
  const right = xr > m.l + iw * 0.62;
  svg.append(el("text", { x: xr + (right ? -5 : 5), y: m.t - 9, "text-anchor": right ? "end" : "start", class: "lbl-real" },
    `real ${FMT[card.fmt](real)}`));
  // label the house's pile once, beside its tallest bar
  if (prop.verdict === "fixed") {   // one bar, under the real line: say so on its left
    svg.append(el("text", { x: X(bins[0].x0) - 6, y: m.t + ih * 0.55, "text-anchor": "end", class: "lbl-house" },
      `all ${xs.length.toLocaleString("en-US")} decks`));
    return svg;
  }
  const peak = bins.reduce((a, b2) => (b2.c > a.c ? b2 : a));
  const xp = X((peak.x0 + peak.x1) / 2);
  const houseRight = xp < m.l + iw * 0.5;
  const nearReal = Math.abs(xp - xr) < 70;
  svg.append(el("text", {
    x: houseRight ? Math.max(xp, X(prop.null_max)) + 6 : Math.min(xp, X(prop.null_min)) - 6,
    y: nearReal ? m.t + ih * 0.55 : m.t + 12,
    "text-anchor": houseRight ? "start" : "end", class: "lbl-house" }, "house"));
  return svg;
}

/* ------------------------------------------------------------------ cards */
const bets = {};   // id -> "survives" | "dies"

function stampText(prop) {
  return prop.verdict === "dies" && isCloseCall(prop) ? "Close call" : verdictText(prop.verdict);
}
function verdictText(v, prop) {
  if (v === "dies" && prop && isCloseCall(prop)) return "Beats the house, just";
  return { dies: "Beats the house", survives: "House deals it", fixed: "Locked by the rules" }[v];
}
function betIsRight(bet, verdict) {
  return bet === "dies" ? verdict === "dies" : verdict !== "dies";  // locked = survives exactly
}

function buildCard(card) {
  const prop = P[card.id];
  const div = document.createElement("article");
  div.className = `card${card.red ? " red" : ""}`;
  div.id = `card-${card.id}`;
  const corner = `<div class="corner">${card.rank}<span class="s">${card.suit}</span></div>
    <div class="corner br">${card.rank}<span class="s">${card.suit}</span></div>`;
  div.innerHTML = `
  <div class="card-inner">
    <div class="face front">
      ${corner}
      <h3>${card.title}</h3>
      <p class="ask">${T(card.ask)}</p>
      <div class="pip" aria-hidden="true">${card.suit}</div>
      <div class="realval"><span class="num">${FMT[card.fmt](prop.real)}</span><small>in the real Marvel network</small></div>
      <div class="deck-tag">${card.deck}</div>
      <div class="bet">
        <p>Will the shuffled decks deal this too?</p>
        <div class="plaques">
          <button class="plaque survive" data-bet="survives" aria-label="Bet: ${card.title} survives the shuffle">SURVIVES<small>the house deals it</small></button>
          <button class="plaque die" data-bet="dies" aria-label="Bet: ${card.title} dies in the shuffle">DIES<small>only Marvel has it</small></button>
        </div>
      </div>
    </div>
    <div class="face back" aria-live="polite">
      ${corner}
      <div class="stamp ${prop.verdict}">${stampText(prop)}</div>
      <h3>${card.title}</h3>
      <div class="histbox"></div>
      <div class="stats">
        <div><b>${FMT[card.meanFmt || card.fmt](prop.null_mean)}</b><span>house mean</span></div>
        <div><b>${prop.z === null ? "n/a" : FMT.z(prop.z)}</b><span>z-score</span></div>
        <div><b>${FMT.p(prop.p)}</b><span>p (${1 + prop.extreme}/${1 + prop.null.length})</span></div>
      </div>
      <p class="why">${T(WHY[card.id])}</p>
      <div class="result"></div>
    </div>
  </div>`;
  div.querySelector(".histbox").append(histogram(prop, card));
  div.querySelectorAll("[data-bet]").forEach((b) => b.addEventListener("click", () => placeBet(card, b.dataset.bet)));
  return div;
}

function placeBet(card, bet) {
  const prop = P[card.id];
  bets[card.id] = bet;
  const div = document.getElementById(`card-${card.id}`);
  const res = div.querySelector(".result");
  if (bet === "reveal") {
    res.className = "result"; res.textContent = "No bet placed.";
  } else {
    const right = betIsRight(bet, prop.verdict);
    res.className = `result ${right ? "win" : "lose"}`;
    res.textContent = `You bet “${bet === "dies" ? "dies" : "survives"}”: ${right ? "you win a chip." : "the house takes your chip."}`;
  }
  div.classList.add("flipped");
  updateTally();
}

function updateTally() {
  const played = Object.entries(bets).filter(([, b]) => b !== "reveal");
  const right = played.filter(([id, b]) => betIsRight(b, P[id].verdict)).length;
  const stack = document.getElementById("stack");
  stack.innerHTML = played.map(([id, b]) => `<i class="${betIsRight(b, P[id].verdict) ? "won" : ""}"></i>`).join("");
  document.getElementById("tally-text").textContent =
    played.length ? `${right} of ${played.length} bets won` : "No bets yet: 8 cards on the table";
}

/* ------------------------------------------------------------------ scoreboard table */
function buildBoard() {
  const tb = document.querySelector("#board tbody");
  tb.innerHTML = CARDS.map((card) => {
    const p = P[card.id], f = FMT[card.fmt], fm = FMT[card.meanFmt || card.fmt];
    return `<tr>
      <td>${card.rank}${card.suit} ${card.title}</td>
      <td>${f(p.real)}</td>
      <td>${fm(p.null_mean)} ± ${FMT[card.sd](p.null_sd)}</td>
      <td>${f(p.q025)} – ${f(p.q975)}</td>
      <td>${p.z === null ? "n/a" : FMT.z(p.z)}</td>
      <td>${FMT.p(p.p)}</td>
      <td><span class="verdict ${p.verdict}">${verdictText(p.verdict, p)}</span></td>
      <td>${fm(p.er_mean)}</td>
    </tr>`;
  }).join("");
}

/* ------------------------------------------------------------------ slot machine */
function buildSlot() {
  const reels = document.getElementById("reels");
  reels.innerHTML = CARDS.map((card) => `
    <div class="reel${P[card.id].verdict === "fixed" ? " locked" : ""}" id="reel-${card.id}">
      <div class="name">${card.rank}${card.suit} ${card.short}</div>
      <div class="val">–</div>
      <div class="real">real <b>${FMT[card.fmt](P[card.id].real)}</b></div>
    </div>`).join("");
}

let spinning = false;
function pullLever() {
  if (spinning) return;
  spinning = true;
  const lever = document.getElementById("lever");
  lever.classList.add("pulled");
  setTimeout(() => lever.classList.remove("pulled"), 450);
  const n = DATA.meta.n_shuffles;
  const deal = Math.floor(Math.random() * n);
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let done = 0;
  CARDS.forEach((card, k) => {
    const reel = document.getElementById(`reel-${card.id}`);
    const val = reel.querySelector(".val");
    const prop = P[card.id];
    const land = () => {
      reel.classList.remove("spinning");
      val.textContent = FMT[card.fmt](prop.null[deal]);
      if (++done === CARDS.length) spinning = false;
    };
    if (reduced) { land(); return; }
    reel.classList.add("spinning");
    const until = performance.now() + 500 + 160 * k;
    const tick = () => {
      if (performance.now() >= until) { land(); return; }
      val.textContent = FMT[card.fmt](prop.null[Math.floor(Math.random() * n)]);
      requestAnimationFrame(() => setTimeout(tick, 45));
    };
    tick();
  });
  const directedSeed = DATA.meta.seed + DATA.meta.directed_seed_offset + deal;
  document.getElementById("deal-no").textContent =
    `Deal #${(deal + 1).toLocaleString("en-US")} of ${n.toLocaleString("en-US")} · seeds ${DATA.meta.seed + deal} (undirected) and ${directedSeed} (directed)`;
}

/* ------------------------------------------------------------------ checks list */
function buildChecks() {
  const tb = document.querySelector("#course tbody");
  tb.innerHTML = CHECKS.course.map((r) => {
    const ours = typeof r.ours === "number"
      ? (Number.isInteger(r.ours) ? r.ours.toLocaleString("en-US")
        : r.what === "reciprocity" ? FMT.pct1(r.ours)
        : r.what.startsWith("friend at least") ? FMT.pct0(r.ours)
        : r.what.startsWith("z-score") ? r.ours.toFixed(1)
        : r.ours.toFixed(r.ours > 5 ? 1 : 3))
      : r.ours;
    return `<tr><td>${r.what}</td><td class="n">${r.course}</td><td class="n">${minus(ours)}</td></tr>`;
  }).join("");
  const maxReal = Math.max(...CHECKS.real_values.map((r) => r.abs_diff));
  document.getElementById("max-real-diff").textContent = maxReal === 0 ? "0" : maxReal.toExponential(0);
  const maxRepro = Math.max(...Object.values(CHECKS.reproduce_from_seeds.max_abs_diff));
  document.getElementById("max-repro-diff").textContent = maxRepro === 0 ? "0" : maxRepro.toExponential(0);
}

/* ------------------------------------------------------------------ boot */
async function boot() {
  try {
    const [a, b] = await Promise.all([fetch("data/casino.json"), fetch("data/checks.json")]);
    if (!a.ok || !b.ok) throw new Error("fetch failed");
    DATA = await a.json();
    CHECKS = await b.json();
  } catch (e) {
    document.querySelectorAll(".needs-data").forEach((n) => {
      n.innerHTML = '<p class="loadfail">The numbers live in <code>data/casino.json</code>. Open this page through a web server (GitHub Pages, or <code>python3 -m http.server</code> in <code>docs/</code>), not as a local file.</p>';
    });
    return;
  }
  DATA.properties.forEach((p) => { P[p.id] = p; });
  bindAll();
  const cards = document.getElementById("cards");
  CARDS.forEach((c) => cards.append(buildCard(c)));
  updateTally();
  buildBoard();
  buildSlot();
  buildChecks();
  document.getElementById("reveal-all").addEventListener("click", () => {
    CARDS.forEach((c) => { if (!bets[c.id]) placeBet(c, "reveal"); });
  });
  document.getElementById("reset-bets").addEventListener("click", () => {
    Object.keys(bets).forEach((k) => delete bets[k]);
    document.querySelectorAll(".card").forEach((c) => c.classList.remove("flipped"));
    updateTally();
  });
  document.getElementById("lever").addEventListener("click", pullLever);
  pullLever();
}
document.addEventListener("DOMContentLoaded", boot);
