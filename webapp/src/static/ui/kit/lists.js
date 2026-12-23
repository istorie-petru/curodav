// Parts of lists and pages:
//   repeatable rows: a host (data-rows-host data-rows-template="<id of a template>") holds rows (data-row); a button with
//     data-rows-add="<host id>" adds one, data-rows-remove drops its own. __IDX__ in the template becomes a number no other row
//     has. Several lines pasted into an input marked data-rows-split make one row each.
//     data-repeatable-add / -template / -remove are the same for rows in a list without a host mark.
//   data-flag-toggle="name" on a button turns a hidden flag on and greys the input named by data-flag-target
//   <cd-bulk-bar prefix="labels" merge="Merge" edit delete="Delete">  the bar that acts on ticked rows (static/bulk_select.js)
//   <cd-pill color="blue" icon="tag" href>Name</cd-pill>, cd.pill(name, {color, icon, href})   a coloured name
//   <cd-breadcrumb><a href>Home</a><a href>Space</a></cd-breadcrumb>
//   <cd-all-apps><cd-app group="Study" href icon current>Library</cd-app>…</cd-all-apps>   opened by [data-all-apps]
(function () {
  "use strict";
  const { h, icon, tr } = cd;

  // ---- rows that are added and removed ----
  let made = 0;
  function addRow(host, after, templateId) {
    const tpl = document.getElementById(templateId || host.getAttribute("data-rows-template"));
    if (!tpl) return null;
    made += 1;
    const holder = h("template");
    holder.innerHTML = tpl.innerHTML.replace(/__IDX__/g, "n" + Date.now().toString(36) + made);
    const row = holder.content.firstElementChild;
    if (!row) return null;
    if (after) after.after(row); else host.append(row);
    return row;
  }
  const focusIn = (row) => { const parts = row && row.querySelector("cd-parts"); if (parts) { setTimeout(() => parts.open(), 0); return; } const field = row && row.querySelector("input:not([type=hidden]):not([type=radio]), textarea"); if (field) field.focus(); };
  document.addEventListener("click", (e) => {
    if (!e.target.closest) return;
    const add = e.target.closest("[data-rows-add], [data-repeatable-add]");
    if (add) {
      e.preventDefault();
      const host = document.getElementById(add.getAttribute("data-rows-add") || add.getAttribute("data-repeatable-add"));
      if (host) focusIn(addRow(host, null, add.getAttribute("data-rows-template") || add.getAttribute("data-repeatable-template")));
      return;
    }
    const child = e.target.closest("[data-rows-add-child]");
    if (child) {
      e.preventDefault();
      const host = child.parentElement.querySelector("[data-rows-host]");
      const row = host && addRow(host, null);
      const parent = child.closest("[data-row]") && child.closest("[data-row]").querySelector("input[name=ev_key]");
      const link = row && row.querySelector("input[name=" + (child.getAttribute("data-rows-link") || "sub_parent") + "]");
      if (link && parent) link.value = parent.value;
      focusIn(row);
      return;
    }
    const remove = e.target.closest("[data-rows-remove], [data-repeatable-remove]");
    if (remove) {
      e.preventDefault();
      const row = remove.closest("[data-row], .contact-multi-row, [data-repeatable-row]");
      if (row) row.remove();
      return;
    }
    const flag = e.target.closest("[data-flag-toggle]");
    if (!flag) return;
    const on = flag.getAttribute("aria-pressed") !== "true", scope = flag.closest("form") || document;
    flag.setAttribute("aria-pressed", String(on));
    const field = scope.querySelector('input[name="' + flag.getAttribute("data-flag-toggle") + '"]');
    if (field) { field.value = on ? "1" : ""; field.dispatchEvent(new Event("change", { bubbles: true })); }
    const target = scope.querySelector('input[name="' + flag.getAttribute("data-flag-target") + '"]');
    if (target) { target.readOnly = on; target.classList.toggle("is-greyed", on); }
  });
  document.addEventListener("paste", (e) => {
    const input = e.target.closest && e.target.closest("input[data-rows-split]");
    const row = input && input.closest("[data-row]"), host = row && row.closest("[data-rows-host]");
    if (!host) return;
    const lines = e.clipboardData.getData("text").split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
    if (lines.length < 2) return;
    e.preventDefault();
    input.value = lines[0];
    let after = row;
    lines.slice(1).forEach((line) => {
      const next = addRow(host, after), field = next && next.querySelector("input[data-rows-split]");
      if (field) field.value = line;
      after = next || after;
    });
  });

  cd.define("bulk-bar", class extends cd.Element {
    build() {
      const p = this.getAttribute("prefix") + "-bulk-";
      const button = (what, label, glyph, kind) => h("button", { type: "button", id: p + what, class: "btn " + (kind || "ghost") + " btn-sm btn-icon-only", title: label, "aria-label": label }, icon(glyph), h("span", { class: "btn-label" }, label));
      this.classList.add("bulk-actions-bar");
      this.id = p + "bar";
      this.replaceChildren(...[button("clear", tr("Clear"), "x"), this.getAttribute("merge") && button("merge", this.getAttribute("merge"), "git-pull-request"),
        this.flag("edit") && button("edit", tr("Edit"), "edit"), button("delete", this.getAttribute("delete") || tr("Delete"), "trash", "danger")].filter(Boolean));
    }
  });

  // The host takes no room of its own: the coloured name inside it is the box a page lays out.
  cd.define("pill", class extends cd.Element {
    build() {
      const href = this.getAttribute("href"), glyph = this.getAttribute("icon");
      const face = h(href ? "a" : "span", { class: "cell-tag cal-" + (this.getAttribute("color") || "gray") + (href ? " label-pill-link" : ""), href, draggable: href ? "false" : null, title: this.getAttribute("title") }, glyph ? icon(glyph) : null, glyph ? " " : null, [...this.childNodes]);
      this.removeAttribute("title");
      this.replaceChildren(face);
    }
  });
  cd.pill = (name, o) => cd("pill", { title: name, ...(o || {}) }, name);

  cd.define("breadcrumb", class extends cd.Element {
    build() {
      this.classList.add("breadcrumb");
      this.setAttribute("role", "navigation");
      this.setAttribute("aria-label", tr("Breadcrumb"));
      const steps = [...this.children];
      this.replaceChildren(...steps.flatMap((step, i) => (i ? [" › ", step] : [step])));
    }
  });

  // ---- every app, at a sidebar's foot ----
  cd.define("all-apps", class extends cd.Element {
    build() {
      const groups = new Map();
      [...this.children].forEach((app) => {
        const name = app.getAttribute("group") || "";
        if (!groups.has(name)) groups.set(name, []);
        groups.get(name).push(h("div", { class: "all-apps-tile" + (app.hasAttribute("current") ? " is-current" : "") }, h("a", { href: app.getAttribute("href"), class: "all-apps-link" },
          h("span", { class: "all-apps-icon" }, icon(app.getAttribute("icon"), "")), h("span", { class: "all-apps-name" }, app.textContent.trim()))));
      });
      this.classList.add("all-apps-panel");
      this.id = "all-apps-panel";
      this.setAttribute("role", "dialog");
      this.setAttribute("aria-label", tr("All apps"));
      this.hidden = true;
      this.replaceChildren(...[...groups].map(([title, tiles]) => h("div", { class: "all-apps-group" }, h("div", { class: "all-apps-title" }, title), h("div", { class: "all-apps-grid" }, tiles))));
    }
    // Beside its button on the side that has room. On a phone the main sidebar's drawer shows it in place, and an app's spans the screen.
    toggle(button) {
      if (this.float && this.float.isOpen()) { this.float.close(); return; }
      this.hidden = false;
      const wide = window.matchMedia("(min-width: 721px)").matches;
      this.float = cd.popover({ panel: this, anchor: button, side: "right", gap: 8, host: this.parentNode, stay: true, onClose: () => { this.hidden = true; button.classList.remove("is-open"); } });
      if (!wide) cd.unplace(this);
      button.classList.add("is-open");
    }
  });
  document.addEventListener("click", (e) => {
    const button = e.target.closest && e.target.closest("[data-all-apps]");
    const panel = button && document.querySelector("cd-all-apps");
    if (panel) panel.toggle(button);
  });
})();
