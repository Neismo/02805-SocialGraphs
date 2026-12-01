// Week 7 page behaviour: typed prompts, the attack-log filter, and the grep box.
// Everything on the page is already in the HTML; this file only adds motion and filtering.
(() => {
  "use strict";
  const params = new URLSearchParams(location.search);
  const calm = params.has("static") || matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (params.has("static")) document.documentElement.classList.add("static");

  // ---------------------------------------------------------------- typed prompts
  // Each command is hidden and typed out once it scrolls into view (skipped for reduced motion).
  if (!calm && "IntersectionObserver" in window) {
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue;
        const el = e.target;
        io.unobserve(el);
        const n = el.textContent.length;
        el.style.setProperty("--n", n);
        el.style.setProperty("--dur", Math.min(1.4, 0.04 * n).toFixed(2) + "s");
        el.classList.remove("waiting");
        el.addEventListener("animationend", () => el.classList.remove("typing"), { once: true });
      }
    }, { rootMargin: "0px 0px -12% 0px" });
    document.querySelectorAll(".cmdline .cmd").forEach((el) => {
      el.classList.add("typing", "waiting");
      io.observe(el);
    });
  }

  // ---------------------------------------------------------------- attack log filter
  const log = document.getElementById("attack-log");
  const keys = document.querySelectorAll("#attack-keys button");
  function showCategory(cat) {
    keys.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.cat === cat)));
    let shown = 0;
    log.querySelectorAll("tbody tr").forEach((tr) => {
      const on = cat === "ALL" || tr.dataset.cat === cat;
      tr.hidden = !on;
      shown += on;
    });
    document.getElementById("attack-count").textContent =
      `${shown} sentence${shown === 1 ? "" : "s"} shown` + (cat === "ALL" ? "" : ` in ${cat}`);
  }
  if (log) {
    keys.forEach((b) => b.addEventListener("click", () => showCategory(b.dataset.cat)));
    showCategory("SARC");
  }

  // ---------------------------------------------------------------- grep box
  const box = document.getElementById("grep-in");
  const out = document.getElementById("grep-out");
  const info = document.getElementById("grep-info");
  if (!box) return;
  let data = null;
  const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const LABEL = { "+": "pos", "-": "neg", "0": "neu" };   // one character per instrument
  const cell = (score, l) => {
    const lab = LABEL[l];
    const sign = score > 0 ? "+" : score < 0 ? "−" : " ";
    return `<td class="num">${sign}${Math.abs(score).toFixed(2)} ${lab}</td>`;
  };
  function render() {
    if (!data) return;
    const q = box.value.trim().toLowerCase();
    const cols = data.sample_columns;
    const rows = q ? data.sample.filter((r) => r[2].toLowerCase().includes(q)) : data.sample;
    info.textContent = `${rows.length} of ${data.sample.length} sampled sentences match` +
      (q ? ` "${box.value.trim()}"` : "") + (rows.length > 25 ? " — showing the first 25" : "");
    out.innerHTML = rows.slice(0, 25).map((r) => {
      const labs = r[7];   // e.g. "+0--": LabMT pos, VADER neu, DistilBERT neg, RoBERTa neg
      const t = esc(r[2]).replace(new RegExp(q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi"),
        (m) => q ? `<mark>${m}</mark>` : m);
      return `<tr><td class="txt">${t}<br><span class="src">${esc(data.pages[r[0]].replace(/_/g, " "))} · ${data.sections[r[1]]}</span></td>` +
        [3, 4, 5, 6].map((c, i) => cell(r[c], labs[i])).join("") + "</tr>";
    }).join("");
  }
  fetch("data/wild.json").then((r) => r.json()).then((d) => { data = d; render(); })
    .catch(() => { info.textContent = "could not load data/wild.json (open the page through a web server)"; });
  box.addEventListener("input", render);
  document.querySelectorAll("#grep-keys button").forEach((b) =>
    b.addEventListener("click", () => { box.value = b.dataset.q; render(); box.focus(); }));
})();
