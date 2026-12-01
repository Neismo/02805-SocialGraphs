// Week 7 figures, drawn in the browser with D3 from the JSON that build_page.py embeds in the page
// (<script type="application/json" id="fig1-data"> and id="fig2-data"). No number is computed here
// except shares (count / n) and percentages for display.
//   Figure 1  the exploit matrix: tests passed per attack category x instrument
//   Figure 2  label shares (neg / neu / pos) per instrument, for groups of Wikipedia sentences
// Exact values appear in a tooltip on hover (mouse), focus (keyboard) or tap (touch).
(() => {
  "use strict";
  const bodies = document.querySelectorAll(".fig-body");
  if (!window.d3) {
    bodies.forEach((el) => { el.innerHTML = '<p class="readout">Could not load D3 from cdnjs, so the figures are missing. Every number is also in data/suite.json and data/wild.json.</p>'; });
    return;
  }
  const params = new URLSearchParams(location.search);
  const calm = params.has("static") || matchMedia("(prefers-reduced-motion: reduce)").matches;
  const read = (id) => JSON.parse(document.getElementById(id).textContent);
  const pct = (x, digits = 1) => (100 * x).toFixed(digits) + "%";
  const num = (x) => x.toLocaleString("en-US");
  const signed = (x) => (x > 0 ? "+" : x < 0 ? "−" : " ") + Math.abs(x).toFixed(2);
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

  // ------------------------------------------------------------------ one shared tooltip
  // Mouse: follows the pointer. Keyboard focus and taps: anchored under the element.
  const tip = d3.select("body").append("div").attr("class", "tip").attr("role", "tooltip").property("hidden", true);
  let owner = null;
  function showTip(html, el, ev) {
    tip.html(html).property("hidden", false);
    owner = el;
    const t = tip.node().getBoundingClientRect();
    const r = el.getBoundingClientRect();
    const mouse = ev && ev.pointerType === "mouse";
    let x = mouse ? ev.clientX + 14 : r.left;
    let y = mouse ? ev.clientY + 18 : r.bottom + 8;
    x = Math.max(8, Math.min(x, innerWidth - t.width - 8));
    if (y + t.height > innerHeight - 8) y = (mouse ? ev.clientY - 12 : r.top - 8) - t.height;
    tip.style("left", `${x}px`).style("top", `${Math.max(8, y)}px`);
  }
  function hideTip(el) {
    if (el && el !== owner) return;
    tip.property("hidden", true);
    owner = null;
  }
  // html(d, event) builds the tooltip text for one element
  function withTip(sel, html) {
    sel.on("pointermove.tip", function (ev, d) { if (ev.pointerType === "mouse") showTip(html(d, ev), this, ev); })
      .on("pointerleave.tip", function (ev) { if (ev.pointerType === "mouse") hideTip(this); })
      .on("focus.tip", function (ev, d) { showTip(html(d, ev), this); })
      .on("blur.tip", function () { hideTip(this); })
      .on("click.tip", function (ev, d) { if (ev.pointerType !== "mouse") showTip(html(d, ev), this); });
  }
  document.addEventListener("pointerdown", (ev) => { if (owner && !owner.contains(ev.target)) hideTip(); });
  addEventListener("scroll", () => { if (owner && document.activeElement !== owner) hideTip(); }, { passive: true });
  addEventListener("keydown", (ev) => { if (ev.key === "Escape") hideTip(); });

  // ------------------------------------------------------------------ Figure 1: the exploit matrix
  (function figure1() {
    const D = read("fig1-data");
    const root = d3.select("#fig1-chart").html("");
    const detail = d3.select("#fig1-detail");
    const itemsOf = (cat) => D.items.filter((it) => it.cat === cat);
    const weak = (c) => c.pass / c.n <= 0.5;          // the amber cells: half or fewer passed

    const grid = root.append("div").attr("class", "mx").attr("role", "group")
      .attr("aria-label", "Exploit matrix. Each cell is a button; activate it to list its sentences.");
    grid.append("div").attr("class", "mx-corner").text("attack");
    grid.selectAll(".mx-head").data(D.keys).join("div").attr("class", "mx-head").text((k) => D.short[k]);

    // one row label, then that row's four cells: appended in reading order, so the CSS grid lines them up
    const cells = [];
    D.categories.forEach((cat) => {
      grid.append("div").attr("class", "mx-row" + (cat === "CTRL" ? " mx-ctrl" : ""))
        .html(`<span class="code">${esc(cat)}</span><span class="name">${esc(D.cat_name[cat])}</span>`);
      D.keys.forEach((k) => {
        const d = { cat, k, c: D.matrix[cat][k], items: itemsOf(cat) };
        cells.push(d);
        grid.append("button").datum(d)
          .attr("class", "mx-cell" + (weak(d.c) ? " weak" : "") + (cat === "CTRL" ? " mx-ctrl" : ""));
      });
    });
    const cellSel = grid.selectAll("button.mx-cell")
      .attr("aria-pressed", "false")
      .attr("aria-label", (d) => `${d.cat} ${D.cat_name[d.cat]}, ${D.short[d.k]}: ${d.c.pass} of ${d.c.n} passed`);
    cellSel.append("span").attr("class", "seg-track").attr("aria-hidden", "true")
      .selectAll("span").data((d) => d.items.map((it) => it.s[d.k][2])).join("span")
      .attr("class", (ok) => "seg" + (ok ? " on" : ""));
    cellSel.append("span").attr("class", "frac").text((d) => `${d.c.pass}/${d.c.n}`);

    // the totals row: one continuous bar per instrument
    grid.append("div").attr("class", "mx-row mx-total").html('<span class="code">ALL ATTACKS</span><span class="name">CTRL excluded</span>');
    const tot = grid.selectAll(".mx-tot").data(D.keys.map((k) => ({ k, t: D.totals[k] }))).join("div")
      .attr("class", "mx-tot").attr("tabindex", 0)
      .attr("aria-label", (d) => `${D.short[d.k]}: ${d.t.pass} of ${d.t.n} attacks passed, ${pct(d.t.pass / d.t.n)}`);
    tot.append("span").attr("class", "tot-track").attr("aria-hidden", "true")
      .append("span").attr("class", "tot-fill").style("width", (d) => pct(d.t.pass / d.t.n, 3));
    tot.append("span").attr("class", "frac").html((d) => `<b>${pct(d.t.pass / d.t.n, 0)}</b> <span>${d.t.pass}/${d.t.n}</span>`);

    withTip(cellSel, (d) => {
      const failed = d.items.filter((it) => !it.s[d.k][2]).map((it) => it.id);
      return `<b>${esc(d.cat)}</b> · ${esc(D.cat_name[d.cat])} × <b>${D.short[d.k]}</b><br>` +
        `passed <b>${d.c.pass} of ${d.c.n}</b> (${pct(d.c.pass / d.c.n)})<br>` +
        `<span class="dim">failed:</span> ${failed.length ? failed.join(" ") : "none"}<br>` +
        `<span class="dim">click or tap to list the sentences</span>`;
    });
    withTip(tot, (d) => `<b>${D.short[d.k]}</b>, all ${d.t.n} attacks<br>passed <b>${d.t.pass}</b> = ${pct(d.t.pass / d.t.n)}`);

    function select(d) {
      cellSel.classed("sel", (e) => e === d).attr("aria-pressed", (e) => String(e === d));
      const want = (it) => it.s[d.k][3];
      detail.html(
        `<p class="detail-head">${esc(d.cat)} (${esc(D.cat_name[d.cat])}) × ${D.short[d.k]}: <b>${d.c.pass}/${d.c.n}</b> passed` +
        (d.cat === "NAME" ? ` <span class="dim">· “want” is ${D.short[d.k]}’s own label for the same frame with Peter Parker</span>` : "") +
        `</p><ol class="detail-list">` +
        d.items.map((it) => {
          const [score, label, ok] = it.s[d.k];
          return `<li class="${ok ? "ok" : "bad"}"><span class="mark">${ok ? "✓" : "✗"}</span>` +
            `<span class="meta">${esc(it.id)} · want ${esc(want(it))} · got <b>${signed(score)} ${esc(label)}</b></span>` +
            `<span class="sent">${esc(it.text)}</span></li>`;
        }).join("") + "</ol>");
    }
    cellSel.on("click.select", (ev, d) => select(d));
    select(cells.find((d) => d.cat === "SARC" && d.k === "distilbert"));
  })();

  // ------------------------------------------------------------------ Figure 2: label shares by section
  (function figure2() {
    const D = read("fig2-data");
    const LABELS = ["neg", "neu", "pos"];
    const LONG = { neg: "negative", neu: "neutral", pos: "positive" };
    let view = "pr";
    let focus = "neu";   // the highlighted label; its share is printed right of each bar

    const legend = d3.select("#fig2-legend");
    legend.append("span").attr("class", "lab").text("highlight:");
    const legendKeys = legend.selectAll("button").data(LABELS).join("button")
      .attr("class", "key lg")
      .html((l) => `<span class="sw ${l}" aria-hidden="true"></span>${LONG[l]}`)
      .on("click", (ev, l) => { focus = l; draw(); });

    const root = d3.select("#fig2-chart").html("");
    const chart = root.append("div").attr("class", "f2");

    const share = (g, k, l) => g.count[k][l] / g.n;
    const tipHtml = (d, ev) => {
      const g = D.groups[d.g];
      const hovered = ev && ev.target && ev.target.dataset ? ev.target.dataset.l : null;
      return `<b>${D.short[d.k]}</b> · ${esc(g.label)}<br><span class="dim">${num(g.n)} sentences</span><br>` +
        LABELS.map((l) => {
          const line = `${LONG[l].padEnd(8, " ")} ${pct(share(g, d.k, l)).padStart(6, " ")}  ${num(g.count[d.k][l]).padStart(6, " ")}`;
          return l === hovered ? `<b>${esc(line)}</b>` : esc(line);
        }).join("<br>");
    };

    function draw() {
      legendKeys.attr("aria-pressed", (l) => String(l === focus));
      const groups = D.views[view];
      const blocks = chart.selectAll(".f2-inst").data(D.keys).join((enter) => {
        const b = enter.append("div").attr("class", "f2-inst");
        b.append("div").attr("class", "f2-name").text((k) => D.short[k]);
        b.append("div").attr("class", "f2-rows");
        return b;
      });
      const rows = blocks.select(".f2-rows").selectAll(".f2-row")
        .data((k) => groups.map((g) => ({ k, g })), (d) => d.g)
        .join((enter) => {
          const r = enter.append("div").attr("class", "f2-row");
          r.append("span").attr("class", "f2-label");
          const bar = r.append("div").attr("class", "f2-bar").attr("tabindex", 0).attr("role", "img");
          bar.selectAll("span").data(LABELS).join("span").attr("class", (l) => `f2-seg ${l}`)
            .attr("data-l", (l) => l).style("width", "0%");
          r.append("span").attr("class", "f2-val");
          return r;
        });
      rows.select(".f2-label").text((d) => D.groups[d.g].label);
      rows.select(".f2-bar")
        .attr("aria-label", (d) => {
          const g = D.groups[d.g];
          return `${D.short[d.k]}, ${g.label}, ${num(g.n)} sentences: ` +
            LABELS.map((l) => `${LONG[l]} ${pct(share(g, d.k, l))}`).join(", ");
        })
        .each(function (d) {
          const g = D.groups[d.g];
          d3.select(this).selectAll(".f2-seg")
            .classed("faded", (l) => l !== focus)
            .transition().duration(calm ? 0 : 450)
            .style("width", (l) => pct(share(g, d.k, l), 3));
        });
      rows.select(".f2-val").text((d) => pct(share(D.groups[d.g], d.k, focus)))
        .attr("class", `f2-val ${focus}`);
      withTip(rows.select(".f2-bar"), tipHtml);
    }

    d3.selectAll("#fig2-views button").on("click", function () {
      view = this.dataset.view;
      d3.selectAll("#fig2-views button").attr("aria-pressed", function () { return String(this.dataset.view === view); });
      hideTip();
      draw();
    });
    draw();

    // the same numbers as a table, for readers who would rather not hover
    const order = ["lead", "publication", "powers", "plot", "plot_fight", "plot_calm", "media", "reception"];
    const head = "<tr><th>instrument</th><th>sentences</th><th>n</th>" + LABELS.map((l) => `<th>${l}</th>`).join("") + "</tr>";
    const body = D.keys.flatMap((k) => order.map((gid) => {
      const g = D.groups[gid];
      return `<tr><th>${D.short[k]}</th><td>${esc(g.label)}</td><td class="num">${num(g.n)}</td>` +
        LABELS.map((l) => `<td class="num">${pct(share(g, k, l))} <span class="dim">(${num(g.count[k][l])})</span></td>`).join("") + "</tr>";
    })).join("");
    d3.select("#fig2-table").html(`<table class="term"><thead>${head}</thead><tbody>${body}</tbody></table>`);
  })();
})();
