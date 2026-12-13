// The Atlas workshop's frame (templates/atlas_maker.html, István 2026-12-12): both side panels fold with chevrons, remembered in this
// browser, and the Map panel's "Used in" follows the map that is open (maker.js tells with an "atlas-map" event).
(function () {
  "use strict";
  const root = document.querySelector("[data-maker]");
  if (!root) return;
  const t = (s, v) => (window.t ? window.t(s, v) : s);

  // Folding: the panel goes, and a chevron at that edge of the map brings it back.
  const KEY = { left: "mk-fold-left", right: "mk-fold-right" };
  function fold(side, shut) {
    root.classList.toggle("is-" + side + "-folded", shut);
    const edge = root.querySelector(`[data-unfold="${side}"]`);
    if (edge) edge.hidden = !shut;
    try { localStorage.setItem(KEY[side], shut ? "1" : ""); } catch (e) { /* private window */ }
    window.dispatchEvent(new Event("resize"));
  }
  root.querySelectorAll("[data-fold]").forEach((b) => b.addEventListener("click", () => {
    fold(b.dataset.fold, true);
    const edge = root.querySelector(`[data-unfold="${b.dataset.fold}"]`);
    if (edge) edge.focus();
  }));
  root.querySelectorAll("[data-unfold]").forEach((b) => b.addEventListener("click", () => fold(b.dataset.unfold, false)));
  for (const side of ["left", "right"]) {
    let shut = false;
    try { shut = localStorage.getItem(KEY[side]) === "1"; } catch (e) { /* private window */ }
    if (shut) fold(side, true);
  }

  // Used in, for the map that is open.
  let current = null;
  const none = () => { const li = document.createElement("li"); li.className = "mk-note"; li.textContent = t("Not used in a document or a note yet."); return li; };
  document.addEventListener("atlas-map", async (e) => {
    const name = e.detail.name || "";
    if (name === current) return;
    current = name;
    const list = document.querySelector("[data-mk-used]");
    if (!name) { list.replaceChildren(none()); return; }
    try {
      const r = await (await fetch("/atlas/used?name=" + encodeURIComponent(name))).json();
      if (name !== current) return;
      list.replaceChildren(...(r.items.length ? r.items.map((it) => {
        const li = document.createElement("li"), a = document.createElement("a");
        a.className = "mk-used-row"; a.href = it.href;
        if (it.kind === "note") a.setAttribute("data-modal", "");
        a.append(window.CCUI.icon(it.kind === "note" ? "notebook" : "file-text"));
        const words = document.createElement("span"); words.className = "mk-layer-words";
        const n = document.createElement("span"); n.className = "mk-layer-name"; n.textContent = it.title;
        const k = document.createElement("span"); k.className = "mk-layer-sum"; k.textContent = it.kind === "note" ? t("Note") : t("Document");
        words.append(n, k); a.append(words); li.append(a);
        return li;
      }) : [none()]));
    } catch (err) { /* Used in stays as it was */ }
  });
})();
