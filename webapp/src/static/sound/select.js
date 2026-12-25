/* Several songs at once: tick them, Ctrl- or Shift-click, or Select in its menu, then act on all of them. */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S) return;
  const { h, icon, chosen } = S;
  S.selected = () => picked();
  S.clearSelection = () => clear();
  S.selectAll = () => { if (!S.table()) return; S.table().list.forEach((_, i) => chosen.add(i)); paint(); };
  const view = document.getElementById("view"), bar = document.getElementById("selection");
  let last = -1;

  const picked = () => { const t = S.table(); return t ? [...chosen].sort((a, b) => a - b).map((i) => t.list[i]).filter(Boolean) : []; };
  function paint() {
    view.classList.toggle("choosing", chosen.size > 0);
    view.querySelectorAll(".snd-line[data-i]").forEach((line) => {
      const on = chosen.has(Number(line.dataset.i));
      line.classList.toggle("chosen", on);
      line.querySelector("[data-pick]").setAttribute("aria-checked", String(on));
    });
    // The header's box: ticked when every song is, a dash when only some are.
    const all = view.querySelector("[data-pick-all]"), total = S.table() ? S.table().list.length : 0;
    if (all) all.setAttribute("aria-checked", !chosen.size ? "false" : chosen.size >= total ? "true" : "mixed");
    bar.hidden = !chosen.size;
    if (!chosen.size) { bar.replaceChildren(); delete bar.dataset.kind; last = -1; return; }
    if (bar.dataset.kind !== kind()) fill();
    bar.querySelector("[data-count]").textContent = chosen.size + " selected";
  }
  const kind = () => { const p = S.table() && S.table().playlist; return p ? p.uid : ""; };
  const clear = () => { chosen.clear(); paint(); };
  // Icon buttons with their names as tooltips; the less used actions wait in ⋯ (István 2026-12-24: a plainer bar).
  function act(label, name, work) {
    return h("button", { type: "button", class: "icon-btn", title: window.t(label), "aria-label": label, onclick: (e) => work(e.currentTarget) }, icon(name));
  }
  const selectAll = () => { S.table().list.forEach((_, i) => chosen.add(i)); paint(); };
  function fill() {
    const playlist = S.table() && S.table().playlist;
    bar.dataset.kind = kind();
    const remove = () => {
      const table = S.table();
      // The places in the playlist, not the paths, so a song kept twice keeps its other copy.
      const shown = table.list.map((t) => t.path), kept = [];
      let at = 0;
      for (const path of playlist.tracks) {
        if (path !== shown[at]) { kept.push(path); continue; }
        if (!chosen.has(at)) kept.push(path);
        at++;
      }
      chosen.clear();
      S.savePlaylist(playlist, kept, "Removed from " + playlist.name);
    };
    const more = (anchor) => window.cd.menu(anchor, [
      { label: "Play next", icon: "list-start", onSelect: () => { S.enqueue(picked(), true); clear(); } },
      { label: "Add to queue", icon: "list-end", onSelect: () => { S.enqueue(picked(), false); clear(); } },
      null,
      { label: "Like", icon: "heart", onSelect: () => S.favouriteAll(picked(), true) },
      { label: "Unlike", icon: "heart-off", onSelect: () => S.favouriteAll(picked(), false) },
      ...(playlist ? [null, { label: "Remove from this playlist", icon: "x", onSelect: remove }] : []),
      null,
      { label: "Select all", icon: "check-square", onSelect: selectAll },
    ], { className: "explorer-context snd-menu" });
    bar.replaceChildren(h("span", { class: "snd-sel-count", "data-count": true }, chosen.size + " selected"),
      act("Play", "play", () => { S.play(picked(), 0); clear(); }),
      act("Add to playlist", "list-plus", () => S.pickPlaylist(picked())),
      act("Edit details", "pencil", () => S.editSongs(picked())),
      act("More", "more", more),
      h("span", { class: "snd-sel-gap" }),
      act("Done", "x", clear));
  }
  function toggle(i, range) {
    if (range && last >= 0) { for (let k = Math.min(last, i); k <= Math.max(last, i); k++) chosen.add(k); }
    else if (chosen.has(i)) chosen.delete(i);
    else chosen.add(i);
    last = i;
    paint();
  }

  // Before the row's own buttons and links see the click.
  view.addEventListener("click", (e) => {
    if (e.target.closest("[data-pick-all]")) {
      e.preventDefault();
      e.stopPropagation();
      const total = S.table() ? S.table().list.length : 0;
      if (chosen.size >= total) clear(); else selectAll();
      return;
    }
    const line = e.target.closest(".snd-line[data-i]");
    if (!line) return;
    const pick = e.target.closest("[data-pick]");
    if (!pick && !e.ctrlKey && !e.metaKey && !e.shiftKey && !chosen.size) return;
    if (!pick && chosen.size && e.target.closest(".icon-btn")) return;
    e.preventDefault();
    e.stopPropagation();
    toggle(Number(line.dataset.i), e.shiftKey);
  }, true);
  view.addEventListener("mousedown", (e) => { if (e.shiftKey && e.target.closest(".snd-line")) e.preventDefault(); });
  document.addEventListener("keydown", (e) => {
    if (e.target.closest("input, textarea") || !document.getElementById("full").hidden) return;
    if (e.key === "Escape" && chosen.size) clear();
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a" && S.table() && S.table().list.length) {
      e.preventDefault();
      selectAll();
    }
  });
  document.addEventListener("snd:chosen", () => { delete bar.dataset.kind; paint(); });
})();
