// <cd-parts label="Session" empty="Add a source">lines (_view_rows.html vf_part), each with one input</cd-parts>
// One value made of several parts that only make sense together (a source with its pages, a work session): the row shows them as one
// line of text and a click opens one menu with a line for each part. A row never opens into several inputs of its own (M13).
// The lines go back into the row, and so into the form, when the menu closes. A button [data-repeatable-remove] in it drops the row.
(function () {
  "use strict";
  const { h, icon, tr } = cd;
  const NAMED = "input[name], textarea[name], select[name]";

  cd.define("parts", class extends cd.Element {
    build() {
      const label = this.getAttribute("label") || "";
      const lines = [...this.childNodes];
      this.classList.add("parts");
      this.replaceChildren(h("button", { type: "button", class: "parts-trigger", "aria-haspopup": "dialog", "aria-expanded": "false", "aria-label": label }, h("span", { class: "parts-text" }), icon("chevron-down")),
        h("div", { class: "parts-panel", role: "dialog", "aria-label": label }, h("div", { class: "vi-edit vf-inline parts-lines" }, lines)));
    }
    wire() {
      this.trigger = this.querySelector(":scope > .parts-trigger");
      this.panel = this.querySelector(":scope > .parts-panel");
      this.trigger.addEventListener("click", () => { if (this.isOpen) this.close(true); else this.open(); });
      this.panel.addEventListener("change", () => this.summarise());
      this.panel.addEventListener("input", () => this.summarise());
      // The panel is back in its row before the click reaches the list that removes the row (lists.js).
      this.panel.addEventListener("click", (e) => { if (e.target.closest("[data-repeatable-remove], a[href]")) this.close(); });
      this.panel.addEventListener("keydown", (e) => {
        if (e.key !== "Enter" || !e.target.matches("input:not([type=checkbox], [type=radio])") || e.target.closest(".multiselect-panel, .dtf")) return;
        e.preventDefault();
        e.stopPropagation();
        this.close(true);
      });
      setTimeout(() => this.summarise(), 0); // once the choices in the lines are drawn
    }
    get isOpen() { return !!(this.float && this.float.isOpen()); }
    open() {
      if (this.isOpen) return;
      const form = this.closest("form");
      if (form && !form.id) form.id = cd.id("form");
      const lent = form ? [...this.panel.querySelectorAll(NAMED)].filter((box) => !box.hasAttribute("form")) : [];
      lent.forEach((box) => box.setAttribute("form", form.id)); // the panel floats outside the form while it is open
      cd.quietAll(this);
      const row = this.closest(".vi-row") || this; // the menu is as wide as its row and stands under it
      this.panel.style.width = Math.min(Math.max(row.offsetWidth, 320), window.innerWidth - 16) + "px";
      this.float = cd.popover({ panel: this.panel, anchor: row, focusTo: this.trigger, home: true, scroll: "follow", onClose: () => {
        lent.forEach((box) => box.removeAttribute("form"));
        row.removeAttribute("aria-expanded");
        this.trigger.setAttribute("aria-expanded", "false");
        this.summarise();
      } });
      row.removeAttribute("aria-expanded"); // the button says it, not its row
      this.trigger.setAttribute("aria-expanded", "true");
      const lines = [...this.panel.querySelectorAll(".vf-part:not([hidden])")], only = lines.length === 1 && lines[0].querySelector("cd-choice");
      if (only) { setTimeout(() => { if (this.isOpen) only.open(); }, 0); return; } // nothing but a choice yet: its list opens with the same click
      if (matchMedia("(pointer: fine)").matches) { const box = this.panel.querySelector("input:not([type=hidden]), textarea"); if (box && !box.closest(".multiselect, .dtf")) box.focus({ preventScroll: true }); }
    }
    close(refocus) { if (this.float) this.float.close(refocus); }
    // What the parts hold, on one line.
    summarise() {
      let line = "";
      this.panel.querySelectorAll(".vf-part:not([hidden]) > .vf-part-v").forEach((v) => {
        const word = this.word(v), part = v.parentElement; // data-say="p. " goes before the value, data-join="–" ties it to the one before
        if (word) line += (line ? part.dataset.join || " · " : "") + (part.dataset.say || "") + word;
      });
      this.trigger.querySelector(".parts-text").textContent = line || this.getAttribute("empty") || tr("Add");
      this.classList.toggle("is-blank", !line);
    }
    word(v) {
        const choice = v.querySelector("cd-choice");
        if (choice) return choice.value && choice.value.length ? choice.querySelector(".ms-summary").textContent.trim() : "";
        const box = v.querySelector(".dtf-input, input:not([type=hidden]), textarea");
        const unit = v.querySelector(".vi-unit");
        return box && box.value.trim() ? box.value.trim() + (unit ? " " + unit.textContent.trim() : "") : "";
    }
  });
})();
