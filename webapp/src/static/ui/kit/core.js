// Curodav's component kit: light DOM custom elements (cd-*), plain JS, no build beyond joining the files
// (scripts/build_static_bundle.py makes ui/kit.js). The rules and the API are in curodav-notes/documentation/rules/components.md.
//
//   cd("date-field", { label, value, onchange: (e) => ... }, ...children)   makes <cd-date-field>
//   cd.h("div", { class: "x" }, "text")                                     makes a plain element
//
// An element's markup is written here and nowhere else: a template writes the tag with its attributes, a script calls cd().
// Attributes are read once, when the element first enters the page; after that its properties change it.
(function () {
  "use strict";
  const t = (text, vars) => (typeof window.t === "function" ? window.t(text, vars) : text.replace(/%\((\w+)\)s/g, (all, name) => (vars && name in vars ? vars[name] : all)));

  function assign(node, props) {
    for (const [key, value] of Object.entries(props || {})) {
      if (value == null || value === false) { if (key in node && node.nodeName.startsWith("CD-") && key !== "class") node[key] = value; continue; }
      if (key === "class") node.className = value;
      else if (node.nodeName.startsWith("CD-") && key in node && !(key in HTMLElement.prototype)) node[key] = value;
      else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? "" : value);
    }
    return node;
  }
  function put(node, kids) {
    kids.flat(Infinity).forEach((kid) => { if (kid != null && kid !== false) node.append(kid.nodeType ? kid : String(kid)); });
    return node;
  }
  const h = (tag, props, ...kids) => put(assign(document.createElement(tag), props), kids);

  // The function every script uses. Services (cd.toast, cd.menu, cd.window...) are added to it by the files after this one.
  const cd = (window.cd = function cd(name, props, ...kids) { return h("cd-" + name, props, ...kids); });

  // A Lucide icon from the page's sprite (templates/_icons_sprite.html, icon_library.js).
  function icon(name, size) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    svg.setAttribute("class", "icon" + (size === "" ? "" : " " + (size || "icon-sm")));
    svg.setAttribute("aria-hidden", "true");
    use.setAttribute("href", "#icon-" + name);
    svg.append(use);
    return svg;
  }

  let serial = 0;
  // Every element of the kit. `build` runs once, when the element is first in the page with its children; a copy of a
  // built element (cloneNode, innerHTML) already holds its markup and only calls `wire`.
  class CdElement extends HTMLElement {
    connectedCallback() {
      if (this.cdReady) return;
      this.make();
    }
    make() { // also called by code that needs the markup before the element is in the page
      if (this.cdReady) return this;
      this.cdReady = true;
      if (!this.hasAttribute("data-cd")) { this.setAttribute("data-cd", ""); this.build(); }
      if (this.wire) this.wire();
      return this;
    }
    build() {}
    flag(name) { return this.hasAttribute(name) && this.getAttribute(name) !== "false"; }
    emit(name) { return this.dispatchEvent(new Event(name, { bubbles: true })); }
    // The attributes meant for the real input inside (name, form, id, data-*...) move to it, so a form, a label's `for` and
    // a script that looks for the input find that one and not the element around it. `own` stay on the element.
    passTo(input, own) {
      const keep = new Set(["class", "hidden", "data-cd", "slot", "style", ...(own || [])]);
      [...this.attributes].forEach((a) => {
        if (keep.has(a.name)) return;
        if (a.name === "input-class") input.className = (input.className + " " + a.value).trim();
        else if (a.name === "label") input.setAttribute("aria-label", a.value);
        else input.setAttribute(a.name, a.value);
        this.removeAttribute(a.name);
      });
      return input;
    }
  }

  function define(name, Class) { if (!customElements.get("cd-" + name)) customElements.define("cd-" + name, Class); }
  // Reads another page of the app. Its <style nonce> belongs to that answer and is dropped first, since this page's policy
  // would refuse it and log an error.
  const parse = (html) => new DOMParser().parseFromString(html.replace(/<style\b[^>]*>[\s\S]*?<\/style\s*>/gi, ""), "text/html");
  // Runs `fn(root)` once the page is ready and again on whatever a window or a swapped part of the page brings in.
  function onContent(fn) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => fn(document)); else fn(document);
    document.addEventListener("cc-modal-content", (e) => fn((e.detail && e.detail.root) || document));
  }
  // A copy of what a <template id> holds, with its elements built, so a script can reach their inputs before showing it.
  function template(id) {
    const node = document.importNode(document.getElementById(id).content.firstElementChild, true);
    [node, ...node.querySelectorAll("*")].forEach((el) => { if (el instanceof CdElement) el.make(); });
    return node;
  }
  // A setting the page carries for its scripts (week start, 12 or 24 hours, region), on <html> or <body>.
  const setting = (name) => document.documentElement.dataset[name] || (document.body && document.body.dataset[name]) || "";
  Object.assign(cd, { setting, onContent, parse, template, h, icon, Element: CdElement, define, tr: t, id: (what) => "cd-" + what + "-" + ++serial });

  define("icon", class extends HTMLElement {
    static observedAttributes = ["name"];
    connectedCallback() { this.draw(); }
    attributeChangedCallback() { if (this.isConnected) this.draw(); }
    draw() { this.replaceChildren(icon(this.getAttribute("name") || "tag", this.getAttribute("size") ?? "icon-sm")); }
  });
})();
