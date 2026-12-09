// The app pages' header bar (templates/_header_bar.html): Back and Forward walk the browser's history (Back greyed on a first
// page), and the / key puts the cursor in the header's search field when no field has it.
(function () {
  "use strict";
  if (window.ccHeaderBar) return;
  window.ccHeaderBar = true;
  const back = document.querySelector("[data-history-back]"), forward = document.querySelector("[data-history-forward]");
  if (back) {
    back.disabled = window.history.length <= 1;
    back.addEventListener("click", () => window.history.back());
  }
  if (forward) forward.addEventListener("click", () => window.history.forward());
  document.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
    const at = document.activeElement;
    if (at && (at.matches("input, textarea, select, [contenteditable]") || at.isContentEditable)) return;
    const field = document.querySelector("[data-header-search]");
    if (!field) return;
    e.preventDefault();
    field.focus();
    field.select();
  });
})();
