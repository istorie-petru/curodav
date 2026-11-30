// The entry window's edition fields (citation_edit_modal.html): choosing an edition fills its file, link and details
// from the data the page carries.
(function () {
  function setField(form, name, value) {
    var input = form.querySelector('[name="' + name + '"]');
    if (input) input.value = value || "";
  }

  function fillEdition(form, scope, uid) {
    var editions = JSON.parse(scope.dataset.editions || "[]");
    var e = editions.find(function (x) { return x.uid === uid; }) || {};
    ["edition", "year", "publisher", "isbn", "url"].forEach(function (k) { setField(form, "ed_" + k, e[k]); });
    var language = form.querySelector('input[name="ed_language"][value="' + (e.language || "") + '"]');
    if (language) { language.checked = true; language.dispatchEvent(new Event("change", { bubbles: true })); }
    var slot = form.querySelector("[data-edition-file]");
    if (slot) {
      var stored = e.source === "local" && e.file_state === "ok";
      var file = slot.querySelector('input[type="file"]');
      if (file) file.value = "";
      var value = slot.querySelector("[data-upload-value]");
      if (value) value.textContent = stored ? e.file_label : value.dataset.empty;
      var open = slot.querySelector("[data-upload-input] a.icon-btn");
      if (open) {
        open.hidden = !stored;
        if (stored) open.href = "/library/editions/" + e.uid + "/file";
      }
      var clear = slot.querySelector("[data-upload-clear]");
      if (clear) clear.hidden = !stored;
      var remove = slot.querySelector("[data-upload-remove]");
      if (remove) remove.value = "";
    }
    var del = scope.querySelector("[data-edition-delete]");
    if (del) {
      del.hidden = !e.uid;
      var box = del.querySelector("input");
      if (box) box.checked = false;
    }
  }

  document.addEventListener("change", function (ev) {
    var t = ev.target;
    if (!t.matches || !t.matches('input[name="edition_uid"]')) return;
    var form = t.closest("form");
    var scope = form && form.querySelector("[data-library-editions]");
    if (scope) fillEdition(form, scope, t.value);
  });
})();
