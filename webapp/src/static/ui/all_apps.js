// "All apps" at a sidebar's foot (layout audit 2026-12-11, option B; _all_apps.html): opens a grouped panel of every app. The main
// sidebar loads this through bundle_b.js; Sound, Pineart and Captures load it on their own pages. Pinning is in Settings.
(function () {
  if (window.ccAllAppsBound) return;
  window.ccAllAppsBound = true;
  function panel() { return document.getElementById("all-apps-panel"); }
  function button() { return document.querySelector("[data-all-apps]"); }
  let release = null;
  function setOpen(open) {
    const p = panel();
    const btn = button();
    if (!p || !btn) return;
    if (release && !open) { const r = release; release = null; r(); }
    p.hidden = !open;
    if (window.CCUI) window.CCUI.unplace(p);
    // Beside its button on the side that has room (rule F15). On a phone it is part of the drawer or spans the screen.
    if (open && window.CCUI) {
      if (window.matchMedia("(min-width: 721px)").matches) window.CCUI.place(p, { anchor: btn, side: "right", gap: 8, keepPosition: true });
      if (!release) release = window.CCUI.floating.open(() => setOpen(false), { panel: p, anchor: btn });
    }
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    btn.classList.toggle("is-open", open);
  }
  document.addEventListener("click", (e) => {
    const target = e.target.closest ? e.target : null;
    if (!target) return;
    const p = panel();
    if (target.closest("[data-all-apps]")) { if (p) setOpen(p.hidden); return; }
    if (p && !p.hidden && !target.closest("#all-apps-panel")) setOpen(false);
  });
  document.addEventListener("keydown", (e) => {
    const p = panel();
    if (e.key === "Escape" && p && !p.hidden) {
      setOpen(false);
      const btn = button();
      if (btn) btn.focus();
    }
  });
})();
