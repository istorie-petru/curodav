// Entry edit modal: older general references are rows (citation dropdown and pages) that a + button adds to; a + button on Sections adds an extra section with its own reference.
(function () {
  let counter = 0;
  document.addEventListener("click", (e) => {
    const add = e.target.closest && e.target.closest("[data-entry-section-add]");
    if (add) {
      e.preventDefault();
      const list = document.getElementById("glossary-section-rows");
      const tpl = document.getElementById("glossary-section-template");
      if (!list || !tpl) return;
      counter += 1;
      list.insertAdjacentHTML("beforeend", tpl.innerHTML.replaceAll("__S__", "n" + Date.now().toString(36) + counter));
      const input = list.lastElementChild && list.lastElementChild.querySelector('input[name="section_title"]');
      if (input) setTimeout(() => input.focus(), 50); // after the text's editor is drawn
      cd.quietAll(list);
      return;
    }
    const btn = e.target.closest && e.target.closest("[data-entry-ref-add]");
    if (!btn) return;
    e.preventDefault();
    const rows = document.getElementById("entry-reference-rows");
    const tmpl = document.getElementById("entry-reference-template");
    if (!rows || !tmpl) return;
    counter += 1;
    rows.insertAdjacentHTML("beforeend", tmpl.innerHTML.replaceAll("__I__", "n" + Date.now().toString(36) + counter));
    const source = rows.lastElementChild && rows.lastElementChild.querySelector("cd-choice");
    if (source && source.open) setTimeout(() => source.open(), 0); // a new reference starts by choosing its source
  });
  // A web page reference takes an address instead of page numbers, and no source takes neither; the unused boxes are disabled so they are not submitted.
  document.addEventListener("change", (e) => {
    const choice = e.target.closest && e.target.closest(".entry-ref-row cd-choice"); // its list floats while it is open
    const radio = choice && (choice.panel || choice).querySelector('input[type="radio"]:checked');
    if (!radio) return;
    const row = choice.closest(".entry-ref-row");
    const web = radio.hasAttribute("data-web");
    const box = (part, on) => { part.hidden = !on; part.querySelector("input").disabled = !on; };
    row.querySelectorAll(".entry-ref-url").forEach((part) => box(part, web));
    row.querySelectorAll(".entry-ref-page").forEach((part) => box(part, !web && !!radio.value));
  });
})();
