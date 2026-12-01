// Week 4 · the seating chart and the conference-room slide.
// Everything drawn here comes from week4.json, written by scripts/week4/analyze.py.
(function () {
  "use strict";

  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const tip = document.getElementById("tip");

  function showTip(text, x, y) {
    tip.textContent = text;
    tip.hidden = false;
    const w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = Math.max(4, Math.min(window.innerWidth - w - 4, x + 12)) + "px";
    tip.style.top = Math.max(4, y - h - 10) + "px";
  }
  const hideTip = () => { tip.hidden = true; };

  fetch("week4.json")
    .then((r) => r.json())
    .then((d) => { renderNMI(d); renderFloor(d); })
    .catch((err) => {
      document.getElementById("floor").textContent = "Could not load week4.json (" + err + ").";
    });

  // ------------------------------------------------------------------ NMI strip plot
  function renderNMI(d) {
    const box = document.getElementById("nmi-plot");
    const Ls = d.louvain.q.map((_, i) => i);            // Louvain seeds 0..9
    const Is = d.infomap.k.map((_, i) => i + 1);        // Infomap seeds 1..10
    const pairs = (a) => { const out = []; for (let i = 0; i < a.length; i++) for (let j = i + 1; j < a.length; j++) out.push([a[i], a[j]]); return out; };
    const LLp = pairs(Ls), IIp = pairs(Is), LIp = [];
    Ls.forEach((a) => Is.forEach((b) => LIp.push([a, b])));
    const rows = [
      { vals: d.nmi.LL, label: "Louvain vs Louvain (different seeds)", name: (k) => `Louvain seed ${LLp[k][0]} vs seed ${LLp[k][1]}`, cls: "" },
      { vals: d.nmi.II, label: "Infomap vs Infomap (different seeds)", name: (k) => `Infomap seed ${IIp[k][0]} vs seed ${IIp[k][1]}`, cls: "" },
      { vals: d.nmi.LI, label: "Louvain vs Infomap", name: (k) => `Louvain seed ${LIp[k][0]} vs Infomap seed ${LIp[k][1]}`, cls: "li" },
    ];

    function draw() {
      const W = Math.max(300, box.clientWidth), rowH = 72, top = 6, H = top + rows.length * rowH + 34;
      const x0 = 0.5, x1 = 1.0, padL = 14, padR = 14;
      const x = (v) => padL + ((v - x0) / (x1 - x0)) * (W - padL - padR);
      let s = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}">`;
      s += `<g class="grid">`;
      for (let t = 0.5; t <= 1.0001; t += 0.1) s += `<line x1="${x(t)}" x2="${x(t)}" y1="${top}" y2="${top + rows.length * rowH}"/>`;
      s += `</g>`;
      rows.forEach((r, ri) => {
        const y = top + ri * rowH;
        const mean = r.vals.reduce((a, b) => a + b, 0) / r.vals.length;
        s += `<text x="${padL}" y="${y + 16}" font-size="13" font-weight="600">${esc(r.label)} · ${r.vals.length} pairs</text>`;
        r.vals.forEach((v, k) => {
          const jitter = (((k * 37) % 13) - 6) * 1.6;   // fixed jitter so dots don't stack
          s += `<circle class="dot ${r.cls}" r="5" cx="${x(v).toFixed(1)}" cy="${(y + 44 + jitter).toFixed(1)}" data-row="${ri}" data-k="${k}"/>`;
        });
        s += `<line class="mean" x1="${x(mean)}" x2="${x(mean)}" y1="${y + 26}" y2="${y + 62}"/>`;
      });
      const ay = top + rows.length * rowH + 4;
      s += `<g class="axis">`;
      for (let t = 0.5; t <= 1.0001; t += 0.1) {
        const anchor = t < 0.55 ? "start" : t > 0.95 ? "end" : "middle";
        s += `<text x="${x(t)}" y="${ay + 14}" text-anchor="${anchor}">${t.toFixed(1)}</text>`;
      }
      s += `<text x="${W / 2}" y="${ay + 30}" text-anchor="middle">NMI (1 = identical org charts)</text></g>`;
      s += `</svg>`;
      box.innerHTML = s;
    }
    draw();
    let t;
    window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(draw, 120); });
    box.addEventListener("mousemove", (ev) => {
      const c = ev.target.closest("circle.dot");
      if (!c) return hideTip();
      const r = rows[+c.dataset.row], k = +c.dataset.k;
      showTip(`${r.name(k)}: NMI ${r.vals[k].toFixed(3)}`, ev.clientX, ev.clientY);
    });
    box.addEventListener("mouseleave", hideTip);
  }

  // ------------------------------------------------------------------ floor plan
  function renderFloor(d) {
    const floor = document.getElementById("floor");
    const badge = document.getElementById("badge");
    const body = badge.querySelector(".badge-body");
    const N = d.security.n_runs;                 // 19 other runs
    const nL = N - d.infomap.k.length;           // other Louvain seeds (9)
    const nI = d.infomap.k.length;               // Infomap seeds (10)
    const people = d.people;
    const depts = Object.fromEntries(d.depts.map((x) => [x.id, x]));
    const teams = Object.fromEntries(d.teams.map((t) => [t.id, t]));
    const teamName = (t) => t.name || `Team ${t.top[0]}`;
    const kept = (p) => p.stayL + p.stayI;
    const bin = (s) => (s === N ? "s4" : s >= 15 ? "s3" : s >= 10 ? "s2" : "s1");

    // rooms in rough historical order; any department not listed is appended
    const order = ["Antiquity", "Indian", "Chinese", "Christian", "Islamic & Jewish", "Early modern",
      "German", "Turn of 20th c.", "Polish", "The Juleses"];
    const rooms = d.depts.slice().sort((a, b) => {
      const ia = order.indexOf(a.short), ib = order.indexOf(b.short);
      return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
    });

    const desks = new Array(people.length);
    const awayDesk = new Array(people.length).fill(false);
    const frag = document.createDocumentFragment();
    rooms.forEach((dept) => {
      const room = document.createElement("section");
      room.className = "room";
      const share = Math.round(100 * dept.secure_share);
      room.innerHTML = `<div class="plaque"><h3>${esc(dept.name)}</h3>` +
        `<p>${dept.size} ${dept.size === 1 ? "person" : "people"} · kept every time: ${share}%<br>` +
        `Most linked: ${esc(dept.top.slice(0, 3).join(", "))}</p></div>`;
      const podsEl = document.createElement("div");
      podsEl.className = "pods";
      // one pod per Infomap team present in this room; home pods first, then by size
      const byTeam = new Map();
      people.forEach((p, i) => { if (p.dept === dept.id) { if (!byTeam.has(p.team)) byTeam.set(p.team, []); byTeam.get(p.team).push(i); } });
      const pods = [...byTeam.entries()].map(([tid, idx]) => ({ tid, idx, away: teams[tid].home !== dept.id }));
      pods.sort((a, b) => (a.away - b.away) || (b.idx.length - a.idx.length));
      pods.forEach((pod) => {
        const el = document.createElement("div");
        el.className = "pod" + (pod.away ? " away" : "");
        pod.idx.sort((a, b) => people[b].deg - people[a].deg);
        pod.idx.forEach((i) => {
          const s = document.createElement("span");
          s.className = "desk " + bin(kept(people[i]));
          s.dataset.i = i;
          s.setAttribute("aria-label", people[i].name);
          el.appendChild(s);
          desks[i] = s;
          awayDesk[i] = pod.away;
        });
        podsEl.appendChild(el);
      });
      room.appendChild(podsEl);
      frag.appendChild(room);
    });
    floor.textContent = "";
    floor.appendChild(frag);

    // ---------------------------------------------------------------- the badge
    function meter(k, n) {
      let s = "";
      for (let j = 0; j < n; j++) s += `<i class="${j < k ? "kept" : ""}"></i>`;
      return s;
    }
    function show(i) {
      const p = people[i], t = teams[p.team], dep = depts[p.dept];
      const links = p.links.map((c, k) => [c, k]).filter((x) => x[0] > 0).sort((a, b) => b[0] - a[0]).slice(0, 4)
        .map(([c, k]) => `${esc(depts[k].short)} ${c}`).join(" · ");
      const teamLine = t.home === p.dept
        ? `${esc(teamName(t))} (${t.size} people, based in this room)`
        : `${esc(teamName(t))} (${t.size} people, mostly in <strong>${esc(depts[t.home].name)}</strong>)`;
      body.innerHTML =
        `<p class="b-name"><a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.name)}</a></p>` +
        `<p class="b-role">${esc(dep.name)} · ${p.deg} links</p>` +
        `<p class="b-blurb">${esc(p.blurb)}</p>` +
        `<div class="b-row"><span class="b-k">Kept in this department in ${kept(p)} of ${N} runs</span>` +
        `<div class="meter" aria-hidden="true">${meter(p.stayL, nL)}<i class="gap"></i>${meter(p.stayI, nI)}</div>` +
        `<span>Louvain ${p.stayL} of ${nL} other seeds · Infomap ${p.stayI} of ${nI} runs</span></div>` +
        `<div class="b-row"><span class="b-k">Infomap's team</span>${teamLine}</div>` +
        `<div class="b-row"><span class="b-k">Links go to</span>${links || "—"}</div>` +
        `<div class="b-row"><span class="b-k">Century list · other lists</span>${esc(p.era)} · ${esc(p.sub || "none")}</div>`;
    }

    let pinned = null;
    function pin(i) {
      if (pinned !== null) desks[pinned].classList.remove("sel");
      pinned = i;
      desks[i].classList.add("sel");
      show(i);
      badge.classList.add("open");
    }
    floor.addEventListener("mouseover", (ev) => {
      const s = ev.target.closest(".desk");
      if (s) show(+s.dataset.i);
    });
    floor.addEventListener("mouseleave", () => { if (pinned !== null) show(pinned); });
    floor.addEventListener("click", (ev) => {
      const s = ev.target.closest(".desk");
      if (s) pin(+s.dataset.i);
    });
    badge.querySelector(".badge-close").addEventListener("click", () => badge.classList.remove("open"));

    // ---------------------------------------------------------------- search
    const list = document.getElementById("who-list");
    const byName = new Map();
    people.forEach((p, i) => byName.set(p.name.toLowerCase(), i));
    list.innerHTML = people.map((p) => p.name).sort((a, b) => a.localeCompare(b)).map((n) => `<option value="${esc(n)}">`).join("");
    const input = document.getElementById("who");
    function find() {
      const i = byName.get(input.value.trim().toLowerCase());
      if (i === undefined) return;
      document.querySelectorAll(".desk.found").forEach((x) => x.classList.remove("found"));
      desks[i].classList.add("found");
      desks[i].scrollIntoView({ block: "center", behavior: "smooth" });
      pin(i);
    }
    input.addEventListener("change", find);
    input.addEventListener("keydown", (ev) => { if (ev.key === "Enter") find(); });

    // ---------------------------------------------------------------- filters
    document.querySelectorAll(".filters button").forEach((b) => b.addEventListener("click", () => {
      document.querySelectorAll(".filters button").forEach((x) => x.classList.toggle("on", x === b));
      const f = b.dataset.filter;
      floor.classList.toggle("dim", f !== "all");
      desks.forEach((s, i) => {
        const hit = f === "moved" ? kept(people[i]) <= Math.floor(N / 2) : f === "away" ? awayDesk[i] : true;
        s.classList.toggle("hit", hit);
      });
    }));
  }
})();
