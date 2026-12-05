/* Several songs at once: tick them, Ctrl- or Shift-click, or press and hold, then act on all of them. */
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
    bar.hidden = !chosen.size;
    if (!chosen.size) { bar.replaceChildren(); delete bar.dataset.kind; last = -1; return; }
    if (bar.dataset.kind !== kind()) fill();
    bar.querySelector("[data-count]").textContent = chosen.size + " selected";
  }
  const kind = () => { const p = S.table() && S.table().playlist; return p ? p.uid : ""; };
  const clear = () => { chosen.clear(); paint(); };
  function act(label, name, work) {
    return h("button", { type: "button", class: "btn ghost btn-sm", title: label, "aria-label": label, onclick: (e) => work(e.currentTarget) }, icon(name), h("span", {}, label));
  }
  function fill() {
    const playlist = S.table() && S.table().playlist;
    bar.dataset.kind = kind();
    bar.replaceChildren(h("strong", { "data-count": true }, chosen.size + " selected"),
      act("Play", "play", () => { S.play(picked(), 0); clear(); }),
      act("Play next", "list-start", () => { S.enqueue(picked(), true); clear(); }),
      act("Add to queue", "list-end", () => { S.enqueue(picked(), false); clear(); }),
      act("Add to playlist", "list-plus", () => S.pickPlaylist(picked())),
      act("Edit details", "pencil", () => S.editSongs(picked())),
      act("Like", "heart", () => S.favouriteAll(picked(), true)),
      act("Unlike", "heart-off", () => S.favouriteAll(picked(), false)),
      ...(playlist ? [act("Remove", "trash", () => {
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
      })] : []),
      act("Select all", "check-square", () => { S.table().list.forEach((_, i) => chosen.add(i)); paint(); }),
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
    const line = e.target.closest(".snd-line[data-i]");
    if (!line) return;
    const pick = e.target.closest("[data-pick]");
    if (!pick && !e.ctrlKey && !e.metaKey && !e.shiftKey && !chosen.size) return;
    if (!pick && chosen.size && e.target.closest(".icon-btn")) return;
    e.preventDefault();
    e.stopPropagation();
    toggle(Number(line.dataset.i), e.shiftKey);
  }, true);
  // A finger held on a row chooses it; the mouse's right button opens the menu instead (menus.js).
  let touched = false;
  view.addEventListener("pointerdown", (e) => { touched = e.pointerType === "touch"; }, true);
  view.addEventListener("contextmenu", (e) => {
    const line = e.target.closest(".snd-line[data-i]");
    if (!line || !touched) return;
    e.preventDefault();
    e.stopPropagation();
    if (!chosen.has(Number(line.dataset.i))) toggle(Number(line.dataset.i), false);
  });
  view.addEventListener("mousedown", (e) => { if (e.shiftKey && e.target.closest(".snd-line")) e.preventDefault(); });
  document.addEventListener("keydown", (e) => {
    if (e.target.closest("input, textarea") || !document.getElementById("full").hidden) return;
    if (e.key === "Escape" && chosen.size) clear();
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a" && S.table() && S.table().list.length) {
      e.preventDefault();
      S.table().list.forEach((_, i) => chosen.add(i));
      paint();
    }
  });
  document.addEventListener("snd:chosen", () => { delete bar.dataset.kind; paint(); });
})();
