// The figure and the Explorer table. Every number comes from data.json, which
// scripts/week1/analyze_fence.py writes; this file only lays things out.
(async function () {
  const data = await (await fetch("data.json")).json();
  const SVG = "http://www.w3.org/2000/svg";
  const short = t => t.replace(/\s*\(.*\)$/, "");
  const esc = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const name = {};
  data.outsiders.forEach(r => { name[r.id] = r.name; });
  data.gained.forEach(g => { name[g.id] = g.name; });
  const isolates = data.outsiders.filter(r => r.group === "isolate");
  const island = data.outsiders.filter(r => r.group === "island");

  // What we read on the pages that stay alone (August text). Reading, not computing.
  const READING = {
    "Charcoal (comics)": "Thunderbolts member, made for a fan contest. His page links to no hero: only to the Thunderbolts, the Secret Empire, and the villains Arnim Zola and Graviton. A copyright dispute meant Marvel chose not to bring him back.",
    "Illuminator (Marvel Comics)": "Christian hero from a 1993 collaboration with the publisher Thomas Nelson.",
    "Sean and Chris": "Twins from NEW-GEN (2010), a series with its own world and cast.",
    "Solarman": "Created for Pendulum Press (1979); two Marvel issues in 1989.",
    "Doctor Gorpon": "A 1991 three-issue mini-series from Malibu Comics.",
    "Judex": "French masked avenger from a 1916 silent film serial.",
    "Marshal Law": "Superhero satire by Pat Mills and Kevin O'Neill, first published by Marvel's Epic imprint (1987).",
  };

  // ------------------------------------------------------------ wiki-source -> text
  // The link behind the edge arrives wrapped in «…»; it is shown highlighted.
  function wikiToHtml(src) {
    let s = src;
    const mark = () => s.indexOf("«");
    s = s.replace(/<ref[^>]*\/>/g, "").replace(/<ref[^>]*>[^]*?<\/ref>/g, "");
    // a reference, tag or template cut in half at either end of the snippet
    const close = s.indexOf("</ref>");
    if (close >= 0 && mark() > close) s = s.slice(close + 6);
    const gt = s.indexOf(">"), lt = s.indexOf("<");
    if (gt >= 0 && (lt < 0 || gt < lt) && mark() > gt) s = s.slice(gt + 1);
    const open = s.lastIndexOf("<");
    if (open > s.lastIndexOf(">") && open > s.indexOf("»")) s = s.slice(0, open);
    let before;
    do { before = s; s = s.replace(/\{\{[^{}«»]*\}\}/g, ""); } while (s !== before);
    s = s.replace(/^[^{}«]*?\}\}/, "");
    const brace = s.lastIndexOf("{{");
    if (brace > s.indexOf("»")) s = s.slice(0, brace);
    const shown = t => t.includes("|") ? t.slice(t.lastIndexOf("|") + 1) : t;
    s = s.replace(/<[^>]*>/g, " ").replace(/'{2,}/g, "")
      .replace(/^([^\[\]«]*?)\]\]/, (m, t) => shown(t))        // link cut at the start
      .replace(/\[\[([^\]]*)$/, (m, t) => shown(t));             // link cut at the end
    s = esc(s)
      .replace(/\[\[([^\]|]*)\|([^\]]*)\]\]/g, "$2")
      .replace(/\[\[([^\]]*)\]\]/g, "$1")
      .replace(/\[https?:\/\/\S+\s*([^\]]*)\]?/g, "$1")                   // [url label] -> label
      .replace(/\{\{\s*ubl\|([^{}]*)\}\}/gi, (m, t) => t.split("|").join(", "))   // infobox lists
      .replace(/«/g, "<mark>").replace(/»/g, "</mark>")
      .replace(/\s+/g, " ").trim();
    return "…" + s + "…";
  }
  const evidence = {};
  data.evidence.forEach(e => { evidence[e.source + "|" + e.target] = e; });
  function quotes(a, b) {          // the sentence(s) behind the pair a–b, from whichever page links
    return [[a, b], [b, a]].filter(([s, t]) => evidence[s + "|" + t]).map(([s, t]) => {
      const e = evidence[s + "|" + t];
      const via = e.via ? `<span class="via">written as [[${esc(e.via)}]], a redirect to ${esc(name[t] || t)}</span>` : "";
      return { from: name[s] || s, to: name[t] || t, html: wikiToHtml(e.snippet), via };
    });
  }

  // ------------------------------------------------------------ tooltip
  const tip = document.getElementById("tip");
  function showTip(html, ev) {
    tip.innerHTML = html;
    tip.style.display = "block";
    const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
    let x = ev.clientX + pad, y = ev.clientY + pad;
    if (x + w > window.innerWidth - 8) x = Math.max(8, ev.clientX - w - pad);
    if (y + h > window.innerHeight - 56) y = Math.max(8, ev.clientY - h - pad);
    tip.style.left = x + "px"; tip.style.top = y + "px";
  }
  const hideTip = () => { tip.style.display = "none"; };

  // ------------------------------------------------------------ the figure
  const chart = document.getElementById("chart");
  const links = data.links.filter(l => isolates.some(r => r.id === l.a));
  const leftIndex = Object.fromEntries(isolates.map((r, i) => [r.id, i]));
  const mean = xs => xs.reduce((a, b) => a + b, 0) / xs.length;
  // right column ordered by the mean row of the isolates that link there (fewer crossings)
  const bary = id => mean(links.filter(l => l.b === id).map(l => leftIndex[l.a]));
  const right = data.gained.filter(g => links.some(l => l.b === g.id))
    .sort((p, q) => bary(p.id) - bary(q.id) || q.from_roster - p.from_roster);
  const colour = g => g.in_giant ? "var(--in)" : "var(--out)";

  function el(tag, attrs, parent) {
    const e = document.createElementNS(SVG, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }

  // click a name to keep its links lit (a second click, or a click on empty chart, lets go)
  let pinned = null, edgesOf = {}, rowOf = {};
  function applyPin() {
    chart.classList.toggle("pinned", pinned !== null);
    chart.querySelectorAll(".pin").forEach(e => e.classList.remove("pin"));
    if (pinned === null) return;
    (edgesOf[pinned] || []).forEach(p => p.classList.add("pin"));
    if (rowOf[pinned]) rowOf[pinned].classList.add("pin");
  }

  function draw() {
    const shut = chart.classList.contains("shut");
    chart.innerHTML = "";
    const W = Math.max(300, chart.clientWidth);
    const font = W < 520 ? 12 : 14;
    const rowH = W < 520 ? 26 : 28;
    const top = 26, H = top + Math.max(isolates.length, right.length) * rowH + 8;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H }, chart);

    // measure the labels so the columns fit the names
    const probe = el("text", { class: "lbl", style: `font-size:${font}px` }, svg);
    const width = t => { probe.textContent = t; return probe.getComputedTextLength(); };
    const leftW = Math.min(W * 0.4, Math.max(...isolates.map(r => width(short(r.name))))) + 14;
    const narrow = W < 520;                  // phones: the roster counts live in the tooltip and Explorer
    chart.parentElement.classList.toggle("narrow", narrow);
    const rightLabel = g => short(g.name) + (narrow ? "" : "  " + g.from_roster);
    const rightW = Math.min(W * 0.45, Math.max(...right.map(g => width(rightLabel(g))))) + 14;
    probe.remove();
    const x1 = leftW, x2 = W - rightW;
    const yL = i => top + (i + 0.5) * ((H - top - 8) / isolates.length);
    const yR = j => top + (j + 0.5) * ((H - top - 8) / right.length);

    el("text", { x: x1, y: 14, "text-anchor": "end", class: "num" }, svg).textContent = "the 17 isolates";
    el("text", { x: x2, y: 14, class: "num" }, svg).textContent = "behind the fence";

    const edges = {}, hits = [];
    edgesOf = edges; rowOf = {};
    svg.addEventListener("click", () => { pinned = null; applyPin(); hideTip(); });
    const gEdges = el("g", {}, svg);
    links.forEach(l => {
      const i = leftIndex[l.a], j = right.findIndex(g => g.id === l.b), g = right[j];
      const xm = (x1 + x2) / 2;
      const d = `M${x1},${yL(i)} C${xm},${yL(i)} ${xm},${yR(j)} ${x2},${yR(j)}`;
      const path = el("path", { d, class: "edge", stroke: colour(g) }, gEdges);
      (edges[l.a] = edges[l.a] || []).push(path);
      (edges[l.b] = edges[l.b] || []).push(path);
      const hit = el("path", { d, class: "hit" }, gEdges);
      hits.push(hit);
      const html = () => quotes(l.a, l.b).map(q =>
        `<b>${esc(short(q.from))} → ${esc(short(q.to))}</b>${q.html}${q.via}`).join("<hr>");
      const on = ev => { path.classList.add("on"); showTip(html(), ev); };
      hit.addEventListener("pointerenter", on);
      hit.addEventListener("pointermove", ev => { if (ev.pointerType === "mouse") on(ev); });
      hit.addEventListener("pointerleave", () => { path.classList.remove("on"); hideTip(); });
      hit.addEventListener("click", ev => { ev.stopPropagation(); on(ev); });
    });

    function row(parent, x, y, w, anchor, label, extra, dot, tipHtml, key) {
      const g = el("g", { class: "row", tabindex: 0, role: "button", "aria-label": label }, parent);
      rowOf[key] = g;
      el("rect", { x: anchor === "end" ? x - w : x, y: y - rowH / 2, width: w, height: rowH }, g);
      const t = el("text", { x: anchor === "end" ? x - 12 : x + 12, y: y + font * 0.35, "text-anchor": anchor,
        class: "lbl", style: `font-size:${font}px` }, g);
      t.textContent = label;
      if (extra) {
        const n = el("tspan", { class: "num", dx: 6 }, t);
        n.textContent = extra;
      }
      el("circle", dot, g);
      const on = ev => {
        g.classList.add("on");
        (edges[key] || []).forEach(p => p.classList.add("on"));
        showTip(tipHtml, ev);
      };
      const off = () => { g.classList.remove("on"); (edges[key] || []).forEach(p => p.classList.remove("on")); hideTip(); };
      g.addEventListener("pointerenter", on);
      g.addEventListener("pointerleave", off);
      g.addEventListener("click", ev => {
        ev.stopPropagation();
        pinned = pinned === key ? null : key;
        applyPin(); on(ev);
      });
      g.addEventListener("keydown", ev => {
        if (ev.key !== "Enter" && ev.key !== " ") return;
        ev.preventDefault();
        pinned = pinned === key ? null : key;
        const r = g.getBoundingClientRect();
        applyPin(); on({ clientX: r.left + r.width / 2, clientY: r.bottom });
      });
      g.addEventListener("blur", off);
    }

    const gl = el("g", { class: "left" }, svg);
    isolates.forEach((r, i) => {
      const alone = r.k_after === 0;
      const now = r.today ? `<br>Since August: ${esc(r.today.what)} to ${esc(r.today.to)} (${esc(r.today.on)})` : "";
      const html = `<b>${esc(r.name)}</b>Debut ${r.debut ?? "?"} · links ${r.k_before} → ${r.k_after}` +
        (alone ? `<br>${esc(READING[r.name] || "")}` : `<br>In the big component once opened: ${r.joins_giant ? "yes" : "no"}`) + now;
      row(gl, x1, yL(i), leftW, "end", short(r.name), "", {
        cx: x1, cy: yL(i), r: 4.5,
        fill: alone ? "#fff" : (r.joins_giant ? "var(--in)" : "var(--out)"),
        stroke: alone ? "#6b6b6b" : "#fff", "stroke-width": 2,
      }, html, r.id);
      if (alone && x2 - x1 > 200) {         // on phones the hollow dot and the legend say it
        const t = el("text", { x: x1 + 12, y: yL(i) + 4.5, class: "lone" }, gl);
        t.textContent = "no link to any hero page";
      }
    });
    const gr = el("g", { class: "right" }, svg);
    right.forEach((g, j) => {
      const html = `<b>${esc(g.name)}</b>Not in the course network.<br>Linked from ${g.from_roster} of the 303 roster pages.` +
        `<br>${g.in_giant ? "In the big component." : "In a small island of its own."}`;
      row(gr, x2, yR(j), rightW, "start", short(g.name), narrow ? "" : String(g.from_roster), {
        cx: x2, cy: yR(j), r: 4.5, fill: colour(g), stroke: "#fff", "stroke-width": 2,
      }, html, g.id);
    });
    chart.classList.toggle("shut", shut);
    applyPin();
  }

  // fence shut / opened
  const status = document.getElementById("fig-status");
  const alone = isolates.filter(r => r.k_after === 0).length;
  function setFence(state) {
    chart.classList.toggle("shut", state === "shut");
    document.querySelectorAll("[data-fence]").forEach(b =>
      b.setAttribute("aria-pressed", String(b.dataset.fence === state)));
    pinned = null; applyPin();
    status.textContent = state === "shut"
      ? `Course network: ${isolates.length} isolates, not one link`
      : `${data.reconnected} of ${isolates.length} reconnect · ${data.joined_giant} join the big component · ${alone} alone`;
    hideTip();
  }
  document.querySelectorAll("[data-fence]").forEach(b =>
    b.addEventListener("click", () => setFence(b.dataset.fence)));
  document.addEventListener("click", e => { if (!e.target.closest || !e.target.closest("#chart")) hideTip(); });
  window.addEventListener("scroll", hideTip, { passive: true });

  draw();
  setFence("open");
  let lastW = chart.clientWidth;
  new ResizeObserver(() => {
    if (Math.abs(chart.clientWidth - lastW) > 4) { lastW = chart.clientWidth; draw(); }
  }).observe(chart);

  // ------------------------------------------------------------ Explorer
  const tree = document.getElementById("tree");
  const list = document.getElementById("list");
  const detail = document.getElementById("detail");
  const listStatus = document.getElementById("list-status");
  const icon = id => `<svg aria-hidden="true"><use href="#${id}"/></svg>`;
  const filed = s => s ? s.split(";").map(c => c.replace("Marvel Comics ", "")).join(", ") : "";

  const folders = [
    { label: "Roster (course network)", count: data.snapshot.n, kids: [
      { id: "isolates", label: "Isolates", count: isolates.length },
      { id: "island", label: "Island", count: island.length }] },
    { label: "Behind the fence", count: data.opened.behind, kids: [
      { id: "top", label: "Most linked from the roster", count: data.behind_top.length }] },
    { id: "alone", label: "Still alone", count: data.opened.loners.length },
  ];
  tree.innerHTML = "<ul>" + folders.map(f => {
    const head = f.id
      ? `<button role="treeitem" data-folder="${f.id}">${icon("i-folder")}${f.label} <span class="count">(${f.count})</span></button>`
      : `<span style="display:inline-flex;gap:6px;align-items:center;padding:3px 4px">${icon("i-folder-open").replace("<svg", '<svg style="width:18px;height:18px"')}${f.label} <span class="count">(${f.count})</span></span>`;
    const kids = (f.kids || []).map(k =>
      `<li><button role="treeitem" data-folder="${k.id}">${icon("i-folder")}${k.label} <span class="count">(${k.count})</span></button></li>`).join("");
    return `<li>${head}${kids ? `<ul role="group">${kids}</ul>` : ""}</li>`;
  }).join("") + "</ul>";

  function outsiderTable(rows) {
    return `<table><thead><tr><th class="raised">Name</th><th class="raised num opt">Debut</th>
      <th class="raised num">Links: course → opened</th><th class="raised opt">Big component?</th>
      <th class="raised">Gains links with</th></tr></thead><tbody>` +
      rows.map(r => `<tr data-id="${r.id}" tabindex="0"><td><span class="file">${icon(r.k_after ? "i-file" : "i-file-lone")}${esc(short(r.name))}</span></td>
        <td class="num opt">${r.debut ?? "?"}</td><td class="num">${r.k_before} → ${r.k_after}</td>
        <td class="opt">${r.joins_giant ? "yes" : "no"}</td><td class="why">${r.new.map(n => esc(short(n))).join(", ") || "nobody"}</td></tr>`).join("") +
      "</tbody></table>";
  }
  function outsiderDetail(r) {
    const now = r.today ? `<p class="small">Since August: ${esc(r.today.what)} to <q>${esc(r.today.to)}</q> on ${esc(r.today.on)}.</p>` : "";
    const qs = data.evidence.filter(e => e.source === r.id || e.target === r.id)
      .flatMap(e => quotes(e.source, e.target).filter(q => q.from === name[e.source] && q.to === name[e.target]));
    const body = qs.length
      ? qs.map(q => `<blockquote><cite>On ${esc(short(q.from))}'s page, the link to ${esc(short(q.to))}:</cite>${q.html}${q.via}</blockquote>`).join("")
      : `<p>${esc(READING[r.name] || "No page in the opened folder links here.")}</p>`;
    return `<h3>${esc(r.name)}</h3>${now}${body}`;
  }

  const views = {
    isolates: {
      table: () => outsiderTable(isolates), status: `${isolates.length} object(s)`,
      detail: id => outsiderDetail(isolates.find(r => r.id === id)),
    },
    island: {
      table: () => outsiderTable(island), status: `${island.length} object(s)`,
      detail: id => outsiderDetail(island.find(r => r.id === id)),
    },
    top: {
      table: () => `<table><thead><tr><th class="raised">Name</th><th class="raised num">Roster pages linking</th>
        <th class="raised num">In-degree once opened</th><th class="raised opt">Filed in</th></tr></thead><tbody>` +
        data.behind_top.map((g, i) => `<tr data-id="${i}" tabindex="0"><td><span class="file">${icon("i-file")}${esc(short(g.name))}</span></td>
          <td class="num">${g.from_roster}</td><td class="num">${g.k_in}</td><td class="why opt">${esc(filed(g.subcats))}</td></tr>`).join("") +
        "</tbody></table>",
      status: `${data.behind_top.length} object(s)`,
      detail: i => { const g = data.behind_top[i];
        return `<h3>${esc(g.name)}</h3><p>Not in the course network, yet ${g.from_roster} of the 303 roster pages link here. Wikipedia files it in: ${esc(filed(g.subcats))}.</p>`; },
    },
    alone: {
      table: () => `<table><thead><tr><th class="raised">Name</th><th class="raised opt">In the course network?</th>
        <th class="raised">From reading the page (August text)</th></tr></thead><tbody>` +
        data.opened.loners.map((n, i) => `<tr data-id="${i}" tabindex="0"><td><span class="file">${icon("i-file-lone")}${esc(short(n))}</span></td>
          <td class="opt">${isolates.some(r => r.name === n) ? "yes, an isolate" : "no, behind the fence"}</td><td class="why">${esc(READING[n] || "")}</td></tr>`).join("") +
        "</tbody></table>",
      status: `${data.opened.loners.length} object(s)`,
      detail: () => `<h3>Alone, checked twice</h3><p>No page in the opened folder links to these ${data.opened.loners.length}, and none of the ${data.opened.n} August texts even names them in plain text (${data.opened.loner_plain_mentions} hits).</p>`,
    },
  };

  function select(folder, rowId) {
    const v = views[folder];
    tree.querySelectorAll("button").forEach(b => b.setAttribute("aria-selected", String(b.dataset.folder === folder)));
    list.innerHTML = v.table();
    listStatus.textContent = v.status;
    const rows = [...list.querySelectorAll("tbody tr")];
    const pick = tr => {
      rows.forEach(x => x.classList.toggle("sel", x === tr));
      detail.innerHTML = v.detail(tr.dataset.id);
    };
    rows.forEach(tr => {
      tr.addEventListener("click", () => pick(tr));
      tr.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(tr); } });
    });
    pick(rows.find(tr => tr.dataset.id === rowId) || rows[0]);
  }
  tree.querySelectorAll("button").forEach(b => b.addEventListener("click", () => select(b.dataset.folder)));
  select("isolates");
})();
