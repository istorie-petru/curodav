// Touch devices: no row checkboxes. A long press on a row opens its menu (app.js), whose first item, Select, starts
// picking rows; then taps toggle rows until the selection is cleared (audit 2026-12-16, 4A: a long press is the ⋯ menu,
// as a right click is). It drives the existing .row-select checkboxes, so bulk_select.js and tasks_table.js keep owning
// the selection, the bar and the actions. Feature notes: features/mobile-touch.md.
(function () {
  var ROW = "tr, .contact-row-wrap";
  var toggling = false;

  function rowCheckbox(target) {
    var row = target.closest && target.closest(ROW);
    return row ? row.querySelector(".row-select") : null;
  }

  function toggle(cb) {
    toggling = true;
    cb.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, pointerType: "mouse" }));
    cb.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
    document.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }));
    toggling = false;
  }

  function sync() {
    document.body.classList.toggle("touch-selecting", !!document.querySelector(".row-select:checked"));
  }

  window.ccTouchSelect = {
    toggle: function (cb) {
      toggle(cb);
      sync();
    },
  };

  // While picking, a tap toggles a row instead of opening it.
  document.addEventListener("click", function (e) {
    if (toggling) return;
    if (e.target.closest(".bulk-actions-bar")) {
      setTimeout(sync, 0);
      return;
    }
    if (!document.body.classList.contains("touch-selecting")) return;
    var cb = rowCheckbox(e.target);
    if (!cb) return;
    e.preventDefault();
    e.stopPropagation();
    toggle(cb);
    sync();
  }, true);
})();
