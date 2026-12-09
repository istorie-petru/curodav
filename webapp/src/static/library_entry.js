// A library entry's page (templates/citation_view_modal.html): the side tabs, "Add a field" (the edition rows still empty for
// this kind), Cite (copies the reference) and New note about it.
(function () {
  function toast(message, variant) { if (window.ccToast) window.ccToast({ message: message, variant: variant || "default" }); }

  function fillMenu(menu) {
    var form = document.getElementById("citation-form");
    var list = menu.querySelector("[data-entry-add-list]");
    list.innerHTML = "";
    form.querySelectorAll(".entry-section [data-vf-row].vf-unfilled:not([hidden])").forEach(function (row) {
      var item = document.createElement("button");
      item.type = "button";
      item.className = "action-menu-item";
      item.setAttribute("role", "menuitem");
      item.innerHTML = row.querySelector(".vi-k").innerHTML;
      item.addEventListener("click", function () {
        row.classList.remove("vf-unfilled");
        var value = row.querySelector(".vf-v");
        if (value) value.click();
      });
      list.appendChild(item);
    });
    if (!list.children.length) {
      var none = document.createElement("p");
      none.className = "muted entry-add-none";
      none.textContent = window.t("Every field this kind has is filled");
      list.appendChild(none);
    }
  }

  document.addEventListener("click", function (e) {
    var tab = e.target.closest && e.target.closest("[data-entry-tab]");
    if (tab) {
      var side = tab.closest(".entry-side");
      side.querySelectorAll("[data-entry-tab]").forEach(function (t) {
        var on = t === tab;
        t.classList.toggle("active", on);
        t.setAttribute("aria-selected", on ? "true" : "false");
      });
      side.querySelectorAll("[data-entry-panel]").forEach(function (p) { p.hidden = p.getAttribute("data-entry-panel") !== tab.getAttribute("data-entry-tab"); });
      return;
    }
    var cite = e.target.closest && e.target.closest("[data-entry-cite]");
    if (cite) {
      var text = cite.getAttribute("data-entry-cite");
      var handle = cite.getAttribute("data-entry-handle");
      navigator.clipboard.writeText(text).then(function () {
        toast(handle ? t("Reference copied. In a note, cite it with [@%(handle)s]", { handle }) : t("Reference copied"));
      }, function () { toast("The reference could not be copied", "error"); });
      return;
    }
    var note = e.target.closest && e.target.closest("[data-entry-new-note]");
    if (note) {
      note.disabled = true;
      fetch(note.getAttribute("data-entry-new-note"), { method: "POST", headers: { "X-Requested-With": "fetch" } })
        .then(function (resp) { return resp.json(); })
        .then(function (data) { if (data.url) location.href = data.url; else throw new Error(); })
        .catch(function () { note.disabled = false; toast("The note could not be made", "error"); });
    }
  });
  // The menu is filled as it opens, so it lists only what is still empty.
  document.addEventListener("pointerdown", function (e) {
    var trigger = e.target.closest && e.target.closest("[data-entry-add-field] .action-menu-trigger");
    if (trigger) fillMenu(trigger.closest("[data-entry-add-field]"));
  }, true);
  document.addEventListener("keydown", function (e) {
    var trigger = (e.key === "Enter" || e.key === " ") && e.target.closest && e.target.closest("[data-entry-add-field] .action-menu-trigger");
    if (trigger) fillMenu(trigger.closest("[data-entry-add-field]"));
  }, true);
})();
