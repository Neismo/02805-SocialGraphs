// The desktop: focus, drag, minimise, taskbar and Start menu. No data in here.
(function () {
  const wins = [...document.querySelectorAll(".win")];
  const tasks = document.querySelector(".tasks");
  const wide = () => window.matchMedia("(min-width: 861px)").matches;

  function focusWin(win) {
    wins.forEach(w => w.classList.toggle("focus", w === win));
    tasks.querySelectorAll(".btn").forEach(b =>
      b.setAttribute("aria-pressed", String(b.dataset.win === win.id)));
  }

  // one taskbar button per window
  wins.forEach(win => {
    const b = document.createElement("button");
    b.className = "btn";
    b.dataset.win = win.id;
    b.type = "button";
    const icon = win.querySelector(".appicon");
    b.innerHTML = (icon ? icon.outerHTML : "") +
      `<span class="lbl">${win.dataset.task || win.querySelector("h2").textContent}</span>`;
    b.title = win.querySelector("h2").textContent;
    b.addEventListener("click", () => {
      win.classList.remove("min");
      focusWin(win);
      win.scrollIntoView({ block: "start" });
    });
    tasks.appendChild(b);

    win.addEventListener("pointerdown", () => focusWin(win));
    win.querySelectorAll("[data-min]").forEach(btn =>
      btn.addEventListener("click", e => {
        e.stopPropagation();
        win.classList.toggle("min");
        btn.setAttribute("aria-expanded", String(!win.classList.contains("min")));
      }));
  });

  // the window whose title bar is nearest the top of the screen is the active one
  const io = new IntersectionObserver(entries => {
    const seen = entries.filter(e => e.isIntersecting)
      .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
    if (seen.length) focusWin(seen[0].target);
  }, { rootMargin: "0px 0px -60% 0px" });
  wins.forEach(w => io.observe(w));

  // drag by the title bar (wide screens only; on phones the windows are a plain column)
  wins.filter(w => w.classList.contains("drag")).forEach(win => {
    const bar = win.querySelector(".titlebar");
    let sx, sy, ox = 0, oy = 0, dragging = false;
    bar.addEventListener("pointerdown", e => {
      if (!wide() || e.target.closest("button")) return;
      dragging = true; sx = e.clientX - ox; sy = e.clientY - oy;
      bar.setPointerCapture(e.pointerId);
    });
    bar.addEventListener("pointermove", e => {
      if (!dragging) return;
      ox = e.clientX - sx; oy = e.clientY - sy;
      const maxX = Math.max(0, window.innerWidth - win.getBoundingClientRect().width) ;
      ox = Math.max(-win.offsetLeft, Math.min(ox, maxX - win.offsetLeft));
      win.style.transform = `translate(${ox}px, ${oy}px)`;
    });
    bar.addEventListener("pointerup", () => { dragging = false; });
    bar.addEventListener("dblclick", () => { ox = oy = 0; win.style.transform = ""; });
  });

  // Start menu
  const start = document.querySelector(".start");
  const menu = document.querySelector(".startmenu");
  function setMenu(open) {
    menu.classList.toggle("open", open);
    start.setAttribute("aria-expanded", String(open));
    start.setAttribute("aria-pressed", String(open));
    if (open) menu.querySelector("a").focus();
  }
  start.addEventListener("click", e => { e.stopPropagation(); setMenu(!menu.classList.contains("open")); });
  document.addEventListener("click", e => { if (!menu.contains(e.target)) setMenu(false); });
  document.addEventListener("keydown", e => { if (e.key === "Escape") setMenu(false); });
  menu.querySelectorAll("a").forEach(a => a.addEventListener("click", () => setMenu(false)));

  // the tray clock
  const clock = document.querySelector(".tray time");
  function tick() {
    const d = new Date();
    clock.textContent = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  tick(); setInterval(tick, 30000);

  // "OK" style buttons that just move the story along
  document.querySelectorAll("[data-next]").forEach(b => b.addEventListener("click", () => {
    const next = document.getElementById(b.dataset.next);
    next.classList.remove("min"); focusWin(next); next.scrollIntoView({ block: "start" });
  }));

  if (wins.length) focusWin(wins[0]);
})();
