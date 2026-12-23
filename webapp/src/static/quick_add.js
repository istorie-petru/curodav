(() => {
  // The New window (templates/quick_add.html): a task and an event each have their own form, and the tabs above switch between them. A
  // title typed under one tab goes along to the other.
  // On phones the matches sit right under the title (the column to the right has no room), on wide screens in their own column.
  const PHONE = window.matchMedia("(max-width: 720px)");
  const panel = () => document.querySelector(".quick-add-panel.is-active");
  const title = () => panel() && panel().querySelector('input[name="title"]');

  function placeNext() {
    const side = document.querySelector(".qa-next");
    const split = side && side.closest(".modal-split");
    if (!split) return;
    const row = PHONE.matches && title() && title().closest(".vi-row");
    if (row) row.after(side);
    else if (side.parentNode !== split) split.append(side);
  }

  function setActive(container, kind) {
    container.dataset.active = kind;
    container.querySelectorAll("[data-quick-add-panel]").forEach((p) => p.classList.toggle("is-active", p.dataset.quickAddPanel === kind));
    const save = document.getElementById("quick-add-save");
    if (save) save.setAttribute("form", kind + "-form");
    placeNext();
  }

  function setKind(kind) {
    const container = document.getElementById("quick-add-panels");
    if (!container) return;
    const text = title() ? title().value : "";
    document.querySelectorAll("[data-qa-kind-btn]").forEach((b) => {
      b.classList.toggle("is-active", b.dataset.qaKindBtn === kind);
      b.setAttribute("aria-selected", b.dataset.qaKindBtn === kind ? "true" : "false");
    });
    setActive(container, kind);
    if (!title()) return;
    if (text) title().value = text;
    title().focus();
  }

  document.addEventListener("click", (e) => {
    const t = e.target.closest && e.target.closest("[data-qa-kind-btn]");
    if (t) setKind(t.dataset.qaKindBtn);
  });
  PHONE.addEventListener("change", placeNext);
  cd.onContent(() => {
    const container = document.getElementById("quick-add-panels");
    if (!container) return;
    container.querySelectorAll('input[name="title"]').forEach((box) => box.setAttribute("data-qa-search", "1"));
    setActive(container, container.dataset.active || "task");
  });
})();
