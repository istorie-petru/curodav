// A library entry's page (templates/citation_view_modal.html): the side tabs, "Add a field" (the edition rows still empty for
// this kind), Cite (copies the reference) and New note about it.
(function () {
  function toast(message, variant) { cd.toast({ message: message, variant: variant || "default" }); }

  // "Add a field" lists what is still empty, so it is filled as it opens.
  document.addEventListener("cd-open", function (e) {
    var menu = e.target.closest("[data-entry-add-field]");
    if (!menu) return;
    var rows = Array.from(document.querySelectorAll("#citation-form .entry-section [data-vf-row].vf-unfilled:not([hidden])"));
    menu.setItems(rows.length ? rows.map(function (row) {
      var key = row.querySelector(".vi-k"), glyph = key.querySelector(".icon");
      return { label: key.textContent.trim(), icon: glyph ? glyph.cloneNode(true) : undefined, onSelect: function () {
        row.classList.remove("vf-unfilled");
        var value = row.querySelector(".vf-v");
        if (value) value.click();
      } };
    }) : [cd.h("div", { class: "action-menu-section" }, cd.h("p", { class: "muted entry-add-none" }, window.t("Every field this kind has is filled")))]);
  });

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
})();
