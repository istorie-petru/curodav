/* The right sidebar of the Notebook and the Explorer (István 2026-12-12): a header button shows or hides it, and its left edge
   drags to make it wider or narrower (arrow keys too, a double click goes back to the normal width). Both are kept per page. */
(() => {
  const html = document.documentElement;
  const MIN = 220, MAX = 640;
  const store = (k, v) => { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* storage may be off */ } };
  const read = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const clamp = (w) => Math.max(MIN, Math.min(MAX, Math.min(w, window.innerWidth - 420)));
  function setWidth(w) { if (w) html.style.setProperty("--rsb-w", clamp(w) + "px"); else html.style.removeProperty("--rsb-w"); }
  function paint(button) {
    const hidden = html.hasAttribute("data-rsb-hidden");
    const label = hidden ? "Show the sidebar" : "Hide the sidebar";
    button.setAttribute("aria-pressed", hidden ? "false" : "true");
    button.title = window.t ? window.t(label) : label;
    button.setAttribute("aria-label", button.title);
  }
  function init() {
    const toggles = document.querySelectorAll("[data-rsb-toggle]");
    toggles.forEach((button) => {
      const key = "cc-rsb-hidden-" + button.dataset.rsbToggle;
      if (read(key) === "1") html.setAttribute("data-rsb-hidden", "");
      paint(button);
      button.addEventListener("click", () => {
        const hide = !html.hasAttribute("data-rsb-hidden");
        html.toggleAttribute("data-rsb-hidden", hide);
        store(key, hide ? "1" : "0");
        toggles.forEach(paint);
      });
    });
    document.querySelectorAll("[data-rsb-handle]").forEach((handle) => {
      const key = "cc-rsb-w-" + handle.dataset.rsbHandle;
      const side = handle.parentElement;
      const saved = parseInt(read(key) || "", 10);
      if (saved) setWidth(saved);
      const keep = () => store(key, String(Math.round(side.getBoundingClientRect().width)));
      handle.addEventListener("pointerdown", (e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        handle.setPointerCapture(e.pointerId);
        const right = side.getBoundingClientRect().right;
        html.classList.add("is-rsb-resizing");
        const move = (ev) => setWidth(right - ev.clientX);
        const up = () => { handle.removeEventListener("pointermove", move); handle.removeEventListener("pointerup", up); handle.removeEventListener("pointercancel", up); html.classList.remove("is-rsb-resizing"); keep(); };
        handle.addEventListener("pointermove", move);
        handle.addEventListener("pointerup", up);
        handle.addEventListener("pointercancel", up);
      });
      handle.addEventListener("keydown", (e) => {
        if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
        e.preventDefault();
        setWidth(side.getBoundingClientRect().width + (e.key === "ArrowLeft" ? 16 : -16));
        keep();
      });
      handle.addEventListener("dblclick", () => { setWidth(0); store(key, null); });
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
