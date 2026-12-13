// "All apps" at a sidebar's foot (layout audit 2026-12-11, option B; _all_apps.html): opens a grouped panel of every app. The main
// sidebar loads this through bundle_b.js; Sound, Pineart and Captures load it on their own pages. Pinning is in Settings.
(function () {
  if (window.ccAllAppsBound) return;
  window.ccAllAppsBound = true;
  function panel() { return document.getElementById("all-apps-panel"); }
  function button() { return document.querySelector("[data-all-apps]"); }
  function setOpen(open) {
    const p = panel();
    const btn = button();
    if (!p || !btn) return;
    p.hidden = !open;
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
