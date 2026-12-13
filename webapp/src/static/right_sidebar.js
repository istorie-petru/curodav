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
    document.querySelectorAll("[data-rsb-toggle]").forEach((button) => {
      if (read("cc-rsb-hidden-" + button.dataset.rsbToggle) === "1") html.setAttribute("data-rsb-hidden", "");
      paint(button);
    });
    document.querySelectorAll("[data-rsb-handle]").forEach((handle) => {
      const saved = parseInt(read("cc-rsb-w-" + handle.dataset.rsbHandle) || "", 10);
      if (saved) setWidth(saved);
    });
  }
  // The listeners sit on the document: the Explorer swaps its page in place, header button and handle included.
  document.addEventListener("click", (e) => {
    const button = e.target.closest && e.target.closest("[data-rsb-toggle]");
    if (!button) return;
    const hide = !html.hasAttribute("data-rsb-hidden");
    html.toggleAttribute("data-rsb-hidden", hide);
    store("cc-rsb-hidden-" + button.dataset.rsbToggle, hide ? "1" : "0");
    document.querySelectorAll("[data-rsb-toggle]").forEach(paint);
  });
  const keep = (handle) => store("cc-rsb-w-" + handle.dataset.rsbHandle, String(Math.round(handle.parentElement.getBoundingClientRect().width)));
  document.addEventListener("pointerdown", (e) => {
    const handle = e.target.closest && e.target.closest("[data-rsb-handle]");
    if (!handle || e.button !== 0) return;
    e.preventDefault();
    handle.setPointerCapture(e.pointerId);
    const right = handle.parentElement.getBoundingClientRect().right;
    html.classList.add("is-rsb-resizing");
    const move = (ev) => setWidth(right - ev.clientX);
    const up = () => { handle.removeEventListener("pointermove", move); handle.removeEventListener("pointerup", up); handle.removeEventListener("pointercancel", up); html.classList.remove("is-rsb-resizing"); keep(handle); };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", up);
    handle.addEventListener("pointercancel", up);
  });
  document.addEventListener("keydown", (e) => {
    const handle = e.target.closest && e.target.closest("[data-rsb-handle]");
    if (!handle || (e.key !== "ArrowLeft" && e.key !== "ArrowRight")) return;
    e.preventDefault();
    setWidth(handle.parentElement.getBoundingClientRect().width + (e.key === "ArrowLeft" ? 16 : -16));
    keep(handle);
  });
  document.addEventListener("dblclick", (e) => {
    const handle = e.target.closest && e.target.closest("[data-rsb-handle]");
    if (handle) { setWidth(0); store("cc-rsb-w-" + handle.dataset.rsbHandle, null); }
  });
  document.addEventListener("cc-explorer-swapped", () => document.querySelectorAll("[data-rsb-toggle]").forEach(paint));
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
