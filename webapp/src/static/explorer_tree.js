/* The explorer's folder tree in the sidebar (features/files-explorer.md): the volumes and the folders in them.

   One small module, drawn from data. The page gives the first levels and the way to the current folder as JSON
   (_explorer_sidebar_tree.html); a branch opened later is fetched from /explorer/tree.json once and kept. Which branches are
   open is remembered per browser. The keys are those of a tree view: Up and Down move, Right opens or goes in, Left closes or
   goes up, Home and End jump, Enter opens the folder. Rows keep the classes and data attributes explorer.js drops files and
   items on (.xt-row, data-upload, data-path).

   window.CCTree: mount(nav) draws a tree, current(rel) lights a folder, refresh() fetches the open branches again after a change. */
(function () {
  const STORE = "cc-tree-open";
  const loaded = new Map();  // path -> nodes, kept while the page lives
  let state = null;
  // Under a folder: inside it, or Templates inside C: (kept at the top of the tree, shown in Curodav's volume).
  const inside = (rel) => { const cur = (state && state.current) || ""; return cur.startsWith(rel + "/") || (rel === "Collections" && (cur === "Templates" || cur.startsWith("Templates/"))); };

  const remembered = () => { try { return new Set(JSON.parse(localStorage.getItem(STORE) || "[]")); } catch (e) { return new Set(); } };
  const remember = (open) => { try { localStorage.setItem(STORE, JSON.stringify([...open].slice(-200))); } catch (e) { /* storage off */ } };

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "class") node.className = v; else if (k === "text") node.textContent = v; else node.setAttribute(k, v === true ? "" : v);
    }
    children.flat().forEach((c) => { if (c) node.append(c); });
    return node;
  }

  // The same sprite reference the server draws (deps.icon): <svg class="icon icon-sm"><use href="#icon-name"></use></svg>.
  function icon(name) {
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("class", "icon icon-sm");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS(NS, "use");
    use.setAttribute("href", "#icon-" + name);
    svg.append(use);
    return svg;
  }

  async function children(rel) {
    if (loaded.has(rel)) return loaded.get(rel);
    const response = await fetch("/explorer/tree.json?path=" + encodeURIComponent(rel), { headers: { "X-Requested-With": "fetch" } });
    if (!response.ok) throw new Error("tree");
    const nodes = (await response.json()).nodes || [];
    loaded.set(rel, nodes);
    return nodes;
  }

  function row(node) {
    const li = el("li", { role: "treeitem", "aria-expanded": node.has ? "false" : null, "aria-selected": "false", "data-rel": node.rel, tabindex: "-1",
                          "aria-label": node.name });
    const twisty = node.has ? el("button", { type: "button", class: "xt-twisty", tabindex: "-1", "aria-hidden": "true", "data-xt-toggle": true }, icon("chevron-right"))
                            : el("span", { class: "xt-twisty", "aria-hidden": "true" });
    const label = el("a", { class: "xt-label", href: node.href, tabindex: "-1" }, icon(node.icon || "folder"),
                     el("span", { class: "xt-name", text: node.name }), el("span", { class: "xt-count", text: node.count === "" ? "" : String(node.count ?? "") }));
    li.append(el("div", { class: "xt-row" + (node.volume ? " xt-volume" : ""), "data-upload": node.upload || null, "data-path": node.path || null }, twisty, label));
    if (node.has) {
      const group = el("ul", { class: "xt-group", role: "group" });
      li.append(group);
      if (node.children && node.children.length) {
        loaded.set(node.rel, node.children);
        group.append(...node.children.map(row));
      }
    }
    return li;
  }

  async function open(li, on, keep = true) {
    if (!li || li.getAttribute("aria-expanded") === null) return;
    li.setAttribute("aria-expanded", on ? "true" : "false");
    const rel = li.dataset.rel;
    if (keep) { if (on) state.open.add(rel); else state.open.delete(rel); remember(state.open); }
    if (!on) return;
    const group = li.querySelector(":scope > .xt-group");
    if (group.children.length) return;
    try {
      const nodes = await children(rel);
      group.replaceChildren(...nodes.map(row));
      paint();
      await reopen(group);
    } catch (e) {
      li.setAttribute("aria-expanded", "false");
    }
  }

  // The branches remembered open inside a group open again, fetching what they need.
  function reopen(within) {
    return Promise.all([...within.querySelectorAll(":scope > li[aria-expanded]")].map((li) =>
      state.open.has(li.dataset.rel) || li.dataset.rel === state.current || inside(li.dataset.rel)
        ? open(li, true, false) : null));
  }

  function items() { return [...state.root.querySelectorAll("li[role=treeitem]")].filter((li) => !li.parentElement.closest("li[aria-expanded=false]")); }

  function focus(li) {
    if (!li) return;
    state.root.querySelectorAll("li[tabindex='0']").forEach((x) => x.setAttribute("tabindex", "-1"));
    li.setAttribute("tabindex", "0");
    li.focus({ preventScroll: false });
  }

  function paint() {
    state.root.querySelectorAll(".xt-row.active").forEach((r) => r.classList.remove("active"));
    state.root.querySelectorAll("li[aria-selected=true]").forEach((li) => li.setAttribute("aria-selected", "false"));
    const li = state.root.querySelector("li[data-rel='" + CSS.escape(state.current || "") + "']");
    if (li) {
      li.setAttribute("aria-selected", "true");
      li.querySelector(":scope > .xt-row").classList.add("active");
      li.querySelector(":scope > .xt-row .xt-label").setAttribute("aria-current", "page");
    }
    if (!state.root.querySelector("li[tabindex='0']")) (li || state.root.querySelector("li"))?.setAttribute("tabindex", "0");
  }

  function keys(event) {
    const li = event.target.closest("li[role=treeitem]");
    if (!li) return;
    const list = items();
    const at = list.indexOf(li);
    const expanded = li.getAttribute("aria-expanded");
    switch (event.key) {
      case "ArrowDown": focus(list[at + 1]); break;
      case "ArrowUp": focus(list[at - 1]); break;
      case "Home": focus(list[0]); break;
      case "End": focus(list[list.length - 1]); break;
      case "ArrowRight":
        if (expanded === "false") open(li, true);
        else if (expanded === "true") focus(li.querySelector(":scope > .xt-group > li"));
        break;
      case "ArrowLeft":
        if (expanded === "true") open(li, false);
        else focus(li.parentElement.closest("li[role=treeitem]"));
        break;
      case "Enter": case " ": li.querySelector(":scope > .xt-row .xt-label").click(); break;
      default: return;
    }
    event.preventDefault();
  }

  // The way to the current folder opens (not remembered as opened by hand), so a folder reached from the list shows in the tree.
  async function reveal() {
    const cur = state.current;
    if (!cur) return;
    const parts = cur.split("/");
    const way = parts[0] === "Templates" ? ["Collections"] : [];
    for (let i = 1; i < parts.length; i++) way.push(parts.slice(0, i).join("/"));
    for (const rel of way) {
      const li = state.root.querySelector("li[data-rel='" + CSS.escape(rel) + "']");
      if (!li) return;
      if (li.getAttribute("aria-expanded") === "false") await open(li, true, false);
      if (state.current !== cur) return;  // moved on meanwhile
    }
    paint();
    state.root.querySelector(".xt-row.active")?.scrollIntoView({ block: "nearest" });
  }

  function mount(nav) {
    if (!nav || nav.dataset.treeMounted) return;
    nav.dataset.treeMounted = "1";
    const data = nav.querySelector("script[data-tree-nodes]");
    let nodes = [];
    try { nodes = JSON.parse(data ? data.textContent : "[]"); } catch (e) { nodes = []; }
    const root = nav.querySelector("ul.xt");
    state = { nav, root, open: remembered(), current: nav.dataset.current || "" };
    loaded.set("", nodes);
    root.replaceChildren(...nodes.map(row));
    root.querySelectorAll("li[aria-expanded]").forEach((li) => {
      const filled = li.querySelector(":scope > .xt-group").children.length;
      if (filled && (state.open.has(li.dataset.rel) || inside(li.dataset.rel) || state.current === li.dataset.rel))
        li.setAttribute("aria-expanded", "true");
    });
    paint();
    reopen(root);
    root.querySelectorAll("li[aria-expanded=true] > .xt-group").forEach((g) => reopen(g));
    root.addEventListener("click", (event) => {
      const twisty = event.target.closest("[data-xt-toggle]");
      if (!twisty) return;
      event.preventDefault();
      const li = twisty.closest("li");
      open(li, li.getAttribute("aria-expanded") !== "true");
    });
    root.addEventListener("keydown", keys);
  }

  window.CCTree = {
    mount,
    current(rel) { if (!state) return; state.current = rel || ""; paint(); reveal(); },
    async refresh() {
      if (!state) return;
      loaded.clear();
      const response = await fetch("/explorer/tree.json?path=&open=" + encodeURIComponent(state.current), { headers: { "X-Requested-With": "fetch" } });
      if (!response.ok) return;
      const nodes = (await response.json()).nodes || [];
      const scroll = state.nav.scrollTop;
      loaded.set("", nodes);
      state.root.replaceChildren(...nodes.map(row));
      state.root.querySelectorAll("li[aria-expanded]").forEach((li) => {
        if (li.querySelector(":scope > .xt-group").children.length && (state.open.has(li.dataset.rel) || inside(li.dataset.rel)))
          li.setAttribute("aria-expanded", "true");
      });
      paint();
      await reopen(state.root);
      state.nav.scrollTop = scroll;
    },
  };

  const boot = () => mount(document.querySelector("[data-tree]"));
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
})();
