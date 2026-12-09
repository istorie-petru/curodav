// Maps from Atlas in a note (features/atlas.md). The slash menu's Figure, and a figure's own "add pictures", ask here first: with
// Atlas on and maps in C: > Maps, a small list offers "Pictures from this device" and the maps; a map goes in as a numbered figure
// whose picture is /atlas/maps/<name>, so it shows the map's latest build, and Texign prints it as a vector figure with its sources.
// Without Atlas (the list answers 404) or without maps, the file picker opens as before.
(function () {
  "use strict";

  var maps = null;  // the last list, kept so that the picker can open within the click that asked for it

  function refresh() {
    return fetch("/atlas/maps.json", { headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { return r.ok ? r.json() : { maps: [] }; })
      .then(function (body) { maps = body.maps || []; return maps; }, function () { maps = []; return maps; });
  }

  var open = null;  // the menu shown and its entry in the shared floating rule (outside click and Escape close it)

  function close() {
    if (!open) return;
    window.NotebookFloating.release(open.entry);
    open.el.remove();
    open = null;
  }

  function item(label, sub, run) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "nbslash-item nb-atlas-item";
    b.setAttribute("role", "menuitem");
    var text = document.createElement("span");
    text.className = "nb-atlas-text";
    var title = document.createElement("span");
    title.textContent = label;
    text.appendChild(title);
    if (sub) {
      var small = document.createElement("span");
      small.className = "nbslash-hint nb-atlas-sub";
      small.textContent = sub;
      text.appendChild(small);
    }
    b.appendChild(text);
    b.addEventListener("mousedown", function (e) { e.preventDefault(); });
    b.addEventListener("click", function () { close(); run(); });
    return b;
  }

  function show(at, list, pickFiles, insertMap) {
    close();
    var menu = document.createElement("div");
    menu.className = "nbslash nb-atlas-menu";
    menu.setAttribute("role", "menu");
    menu.setAttribute("aria-label", t("Add a figure"));
    menu.appendChild(item("Pictures from this device", "", pickFiles));
    var head = document.createElement("div");
    head.className = "nb-atlas-head";
    head.textContent = t("Maps from Atlas");
    menu.appendChild(head);
    list.forEach(function (m) { menu.appendChild(item(m.title, m.sub, function () { insertMap(m); })); });
    document.body.appendChild(menu);
    var box = menu.getBoundingClientRect();
    var top = at.bottom + 6;
    if (top + box.height > window.innerHeight - 8) top = Math.max(8, at.top - box.height - 6);
    menu.style.left = Math.max(8, Math.min(at.left, window.innerWidth - box.width - 8)) + "px";
    menu.style.top = Math.round(top) + "px";
    open = { el: menu };
    open.entry = window.NotebookFloating.open(menu, close);
    var first = menu.querySelector("button");
    if (first) first.focus();
  }

  window.NBAtlas = {
    // `at` is where the caret is on screen; `pickFiles` opens the picture picker; `insertMap(map)` puts the map in the note.
    choose: function (at, pickFiles, insertMap) {
      if (maps && maps.length) {
        show(at, maps, pickFiles, insertMap);
        refresh();
        return;
      }
      if (maps) { pickFiles(); refresh(); return; }
      refresh().then(function (list) { if (list.length) show(at, list, pickFiles, insertMap); else pickFiles(); });
    },
    figure: function (map) {
      return { images: [{ src: map.src, alt: map.title }], columns: 1, width: 100, caption: map.title, credit: "", numbered: true };
    },
  };

  refresh();
})();
