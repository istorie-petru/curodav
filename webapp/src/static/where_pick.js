// The event's Where row (István 2026-12-22): a place is picked from the menu; "New place…" opens the typed Address row under it and
// "Online" the Link row, so typing never shares the picked row (_event_view_form.html, routers/calendar.py _where_from).
(() => {
  document.addEventListener("change", (e) => {
    const pick = e.target && e.target.closest && e.target.closest("cd-choice.where-pick");
    if (!pick) return;
    const form = pick.closest("form") || document;
    const value = String(pick.value || "");
    form.querySelectorAll("[data-where-row]").forEach((row) => {
      const show = row.dataset.whereRow === value;
      const was = !row.hidden;
      row.hidden = !show;
      if (show && !was) { const box = row.querySelector("input"); if (box) setTimeout(() => box.focus(), 0); }
    });
  });
})();
