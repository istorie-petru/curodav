// The Notebook editor's toolbar (Tiptap editor): formatting, block type, inserts, and a second row for whatever is
// at the cursor (quote or timeline colour, callout type, table rows and columns, figure layout, link, text colour).
(function () {
  var COLORS = window.NotebookPalette || ["red", "orange", "yellow", "green", "teal", "blue", "purple", "pink", "gray"];
  var CALLOUT_COLORS = { note: "blue", tip: "green", warning: "yellow", danger: "red", important: "purple" };
  var MAX_EDGE = 1600;
  var IMAGE_TYPES = ["image/jpeg", "image/png", "image/gif", "image/webp"];

  function el(tag, cls, attrs) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (attrs) for (var k in attrs) if (attrs[k] != null) e.setAttribute(k, attrs[k]);
    return e;
  }

  var glyphs = {};

  function iconGlyph(name) {
    return '<span class="nbtb-glyph" aria-hidden="true">' + (glyphs[name] || "") + "</span>";
  }

  function toast(message) {
    if (window.ccToast) window.ccToast({ message: message, variant: "error" });
  }

  // Pictures are downscaled in the browser and kept in the image store; the note holds only the URL. The file is decoded with
  // createImageBitmap, not through a blob: address, which the app's content security policy does not allow for images.
  function uploadImage(file) {
    if (IMAGE_TYPES.indexOf(file.type) === -1) return Promise.reject(new Error("Only JPEG, PNG, GIF and WebP images can be added"));
    function send(blob) {
      return fetch("/notebook/images", { method: "POST", headers: { "X-Requested-With": "fetch" }, body: blob })
        .then(function (resp) { return resp.json().then(function (body) { if (!resp.ok) throw new Error(body.error || "The image could not be saved"); return body.url; }); });
    }
    if (file.type === "image/gif" || !window.createImageBitmap) return send(file);
    return createImageBitmap(file).then(function (bitmap) {
      var longest = Math.max(bitmap.width, bitmap.height);
      if (longest <= MAX_EDGE && file.size <= 400000) { bitmap.close && bitmap.close(); return send(file); }
      var scale = Math.min(1, MAX_EDGE / longest);
      var canvas = document.createElement("canvas");
      canvas.width = Math.round(bitmap.width * scale);
      canvas.height = Math.round(bitmap.height * scale);
      canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      bitmap.close && bitmap.close();
      return new Promise(function (resolve, reject) {
        canvas.toBlob(function (blob) { if (blob) resolve(send(blob)); else reject(new Error("The image could not be read")); },
          file.type === "image/png" ? "image/png" : "image/jpeg", 0.85);
      });
    }, function () { throw new Error("The image could not be read"); });
  }

  function build(editor, mount, hooks) {
    try { glyphs = JSON.parse(mount.dataset.toolbarIcons || "{}"); } catch (e) { glyphs = {}; }

    // The quote at the caret becomes a highlight made in the book reader: a window to search and filter them opens, and the
    // chosen one replaces the quote's text, its source line gets the book's citation, and the book joins the document's bibliography.
    var pickHandler = null;
    function pickHighlight() {
      var $from = editor.state.selection.$from;
      var depth = 0;
      for (var d = $from.depth; d > 0; d--) if ($from.node(d).type.name === "blockquote") { depth = d; break; }
      if (!depth) return;
      var from = $from.before(depth);
      var to = $from.after(depth);
      var attrs = $from.node(depth).attrs;
      if (pickHandler) document.removeEventListener("cc-highlight-picked", pickHandler);
      pickHandler = function (e) {
        document.removeEventListener("cc-highlight-picked", pickHandler);
        pickHandler = null;
        var d2 = e.detail || {};
        var content = [{ type: "paragraph", content: [{ type: "text", text: d2.quote || " " }] }];
        if (d2.citation) content.push({ type: "quoteCaption", content: [{ type: "text", text: d2.citation }] });
        editor.chain().focus().insertContentAt({ from: from, to: to }, { type: "blockquote", attrs: attrs, content: content }).run();
        if (mount.dataset.uid && d2.citationUid) {
          var body = new FormData();
          body.set("notebook_uid", mount.dataset.uid);
          body.set("citation_uid", d2.citationUid);
          fetch("/notebook/highlights/attach", { method: "POST", headers: { "X-Requested-With": "fetch" }, body: body });
        }
      };
      document.addEventListener("cc-highlight-picked", pickHandler);
      if (window.CCModal) window.CCModal.open("/notebook/highlights");
    }
    // The bar of the block the caret is in (table, timeline, callout, code, figure) floats over that block.
    var root = el("div", "nbtb nbtb-blockbar", { role: "toolbar", "aria-label": "Block controls" });
    // Formatting lives in a bubble over the selected text; the block under the mouse gets a handle to insert and to act on it.
    var bubble = el("div", "nbtb-bubble", { role: "toolbar", "aria-label": "Format the selected text" });
    bubble.hidden = true;
    document.body.appendChild(bubble);
    // What the caret is in (table, timeline, callout, link, color) is shown on the same row as the other editing choices.
    var rowTwo = el("div", "nbtb-context");
    var rowThree = el("div", "nbtb-context");
    rowTwo.hidden = true;
    rowThree.hidden = true;
    root.hidden = true;
    document.body.appendChild(root);
    var mode = null; // "link" | "color" | null
    var lastSig = "";
    var buttons = [];
    var files = el("input", null, { type: "file", accept: IMAGE_TYPES.join(","), multiple: "multiple", hidden: "hidden" });
    root.appendChild(files);

    function chain() { return editor.chain().focus(); }

    function button(parent, name, label, run, active) {
      var b = el("button", "icon-btn nbtb-btn", { type: "button", title: label, "aria-label": label });
      b.innerHTML = iconGlyph(name);
      b.addEventListener("mousedown", function (e) { e.preventDefault(); });
      b.addEventListener("click", run);
      parent.appendChild(b);
      if (active) buttons.push({ b: b, active: active });
      return b;
    }

    function text(parent, label, run, cls) {
      var b = el("button", "nbtb-text " + (cls || ""), { type: "button" });
      b.textContent = label;
      b.addEventListener("mousedown", function (e) { e.preventDefault(); });
      b.addEventListener("click", run);
      parent.appendChild(b);
      return b;
    }

    function group(parent) {
      var g = el("span", "nbtb-group");
      parent.appendChild(g);
      return g;
    }

    var menuCount = 0;

    function menuShell(triggerHtml, label, cls) {
      var wrap = el("div", "multiselect widget-list-multiselect nbtb-menu " + (cls || ""), { "data-ms": "", "data-ms-mode": "single", "data-ms-label": label });
      var trigger = el("button", "multiselect-trigger ms-trigger", { type: "button", "aria-haspopup": "true", "aria-expanded": "false", title: label, "aria-label": label });
      trigger.innerHTML = triggerHtml;
      trigger.addEventListener("mousedown", function (e) { e.preventDefault(); });
      var panel = el("div", "multiselect-panel ms-panel" + (cls === "nbtb-actions" ? " nbtb-panel-actions" : ""));
      wrap.appendChild(trigger);
      wrap.appendChild(panel);
      return { wrap: wrap, trigger: trigger, panel: panel, name: "nbtb-menu-" + (++menuCount) };
    }

    // The shortcut a button or menu row answers to, written for the keyboard in use.
    var MOD = /Mac|iPhone|iPad/.test(navigator.platform || "") ? "\u2318" : "Ctrl";
    function shortcut(keys) { return keys ? keys.replace("Mod", MOD) : ""; }
    function option(shell, glyph, label, value, keys) {
      var row = el("label", "multiselect-option");
      var radio = el("input", null, { type: "radio", name: shell.name, value: value });
      row.appendChild(radio);
      if (glyph) {
        var g = el("span", "nbtb-glyph");
        g.textContent = glyphs[glyph] || "";
        row.appendChild(g);
      }
      var span = el("span");
      span.textContent = label;
      row.appendChild(span);
      if (keys) {
        var hint = el("kbd", "nbtb-key");
        hint.textContent = shortcut(keys);
        row.appendChild(hint);
      }
      shell.panel.appendChild(row);
      return radio;
    }

    // The app's own single-choice dropdown, filled in by hand: the choice shows in the trigger.
    function dropdown(parent, label, items, onPick) {
      var shell = menuShell('<span class="ms-summary"></span><span class="filter-caret">' + iconGlyph("chevron-down") + "</span>", label, "filter-dropdown");
      shell.trigger.classList.add("filter-dropdown-trigger");
      var summary = shell.trigger.querySelector(".ms-summary");
      var radios = {};
      items.forEach(function (item) {
        var radio = option(shell, null, item[1], item[0]);
        radios[item[0]] = { radio: radio, label: item[1] };
        radio.addEventListener("change", function () { summary.textContent = item[1]; onPick(item[0]); });
      });
      parent.appendChild(shell.wrap);
      return {
        set: function (value) {
          var hit = radios[value];
          if (!hit) { summary.textContent = value; return; }
          hit.radio.checked = true;
          summary.textContent = hit.label;
        },
      };
    }

    // A button that opens a list of actions (nothing stays selected).
    function actionMenu(parent, glyph, label, items) {
      var shell = menuShell(iconGlyph(glyph), label, "nbtb-actions");
      shell.trigger.classList.add("icon-btn", "nbtb-btn");
      items.forEach(function (item) {
        if (item === "-") { shell.panel.appendChild(el("div", "nbtb-menu-sep")); return; }
        var radio = option(shell, item[0], item[1], item[1], item[3]);
        radio.addEventListener("change", function () { radio.checked = false; setTimeout(item[2], 30); });
      });
      parent.appendChild(shell.wrap);
      return shell;
    }

    // A text button (an icon and a word) that opens a list of actions, for a group of related actions such as "Table".
    function labelMenu(parent, glyph, text, items) {
      var shell = menuShell(iconGlyph(glyph) + '<span class="nbtb-menu-text"></span><span class="filter-caret">' + iconGlyph("chevron-down") + "</span>", text, "nbtb-actions");
      shell.trigger.classList.add("nbtb-labeled-trigger");
      shell.trigger.querySelector(".nbtb-menu-text").textContent = text;
      items.forEach(function (item) {
        if (item === "-") { shell.panel.appendChild(el("div", "nbtb-menu-sep")); return; }
        var radio = option(shell, item[0], item[1], item[1], item[3]);
        radio.addEventListener("change", function () { radio.checked = false; setTimeout(item[2], 30); });
      });
      parent.appendChild(shell.wrap);
      return shell;
    }

    // A text button that opens a list of switches (checkboxes), for choices that stay on or off.
    function checkMenu(parent, glyph, text, items) {
      var shell = menuShell(iconGlyph(glyph) + '<span class="nbtb-menu-text"></span><span class="filter-caret">' + iconGlyph("chevron-down") + "</span>", text, "nbtb-actions");
      shell.trigger.classList.add("nbtb-labeled-trigger");
      shell.trigger.querySelector(".nbtb-menu-text").textContent = text;
      items.forEach(function (item) {
        var row = el("label", "multiselect-option");
        var box = el("input", null, { type: "checkbox" });
        box.checked = !!item.checked;
        row.appendChild(box);
        var span = el("span");
        span.textContent = item.label;
        row.appendChild(span);
        shell.panel.appendChild(row);
        box.addEventListener("change", function () { setTimeout(item.run, 30); });
      });
      parent.appendChild(shell.wrap);
      return shell;
    }

    // An icon button for the controls of what the caret is in; `on` marks it as switched on.
    function ibtn(parent, name, label, run, on) {
      var b = button(parent, name, label, run);
      if (on) b.classList.add("is-active");
      return b;
    }

    // A color chosen from a list: each choice shows its color as a dot, and so does the button.
    function colorMenu(parent, label, current, onPick, withNone) {
      var items = (withNone ? [["", "No color"]] : []).concat(COLORS.map(function (c) { return [c, c.charAt(0).toUpperCase() + c.slice(1)]; }));
      var shell = menuShell('<span class="nbtb-dot nb-color-swatch"></span><span class="ms-summary"></span><span class="filter-caret">' + iconGlyph("chevron-down") + "</span>", label, "filter-dropdown");
      shell.trigger.classList.add("filter-dropdown-trigger");
      var summary = shell.trigger.querySelector(".ms-summary");
      var dot = shell.trigger.querySelector(".nbtb-dot");
      var radios = {};
      function paint(value, text) {
        summary.textContent = text;
        if (value) dot.setAttribute("data-color", value); else dot.removeAttribute("data-color");
        dot.classList.toggle("is-none", !value);
      }
      items.forEach(function (item) {
        var row = el("label", "multiselect-option nbtb-color-option");
        var radio = el("input", null, { type: "radio", name: shell.name, value: item[0] });
        row.appendChild(radio);
        var swatch = el("span", "nbtb-dot nb-color-swatch" + (item[0] ? "" : " is-none"));
        if (item[0]) swatch.setAttribute("data-color", item[0]);
        row.appendChild(swatch);
        var span = el("span");
        span.textContent = item[1];
        row.appendChild(span);
        shell.panel.appendChild(row);
        radios[item[0]] = { radio: radio, label: item[1] };
        radio.addEventListener("change", function () { paint(item[0], item[1]); onPick(item[0]); });
      });
      parent.appendChild(shell.wrap);
      var hit = current === undefined ? null : radios[current];
      if (hit) { hit.radio.checked = true; paint(current, hit.label); } else paint("", current === undefined ? label : (withNone ? "No color" : label));
    }

    var STYLES = [
      ["paragraph", "Paragraph", function () { chain().setParagraph().run(); }],
      ["h1", "Heading 1", function () { chain().setHeading({ level: 1 }).run(); }],
      ["h2", "Heading 2", function () { chain().setHeading({ level: 2 }).run(); }],
      ["h3", "Heading 3", function () { chain().setHeading({ level: 3 }).run(); }],
      ["h4", "Heading 4", function () { chain().setHeading({ level: 4 }).run(); }],
      ["h5", "Heading 5", function () { chain().setHeading({ level: 5 }).run(); }],
      ["quote", "Quote", function () { chain().toggleBlockquote().run(); }],
      ["code", "Code block", function () { chain().toggleCodeBlock().run(); }],
    ];
    var blockSelect = null;

    // A new empty line goes below the block the caret (or the handle) is on; it becomes the chosen block, or opens the slash
    // menu, which lists every block the editor has.
    function insertBlock(node, command, slash) {
      var at = handleBlock || topBlock();
      var pos = at ? at.pos + at.node.nodeSize : editor.state.doc.content.size;
      var c = editor.chain().focus().insertContentAt(pos, node || { type: "paragraph" }).setTextSelection(pos + 1);
      if (command) c = c[command]();
      c.run();
      if (slash) document.execCommand("insertText", false, "/");
    }
    // The bubble keeps the everyday marks; text styles, lists, colour and clearing sit in its "..." menu.
    blockSelect = { set: function () {} };
    function toggleList(name, toggle) {
      return function () { if (editor.isActive(name)) chain().unwrapList().run(); else chain()[toggle]().run(); };
    }
    // The bubble: one labelled Style menu (what the text is: paragraph, heading, quote, list; its colour; clearing it), then the
    // everyday marks and links as buttons with tooltips.
    labelMenu(bubble, "pilcrow", "Style", [
      ["pilcrow", "Text", function () { chain().setParagraph().run(); }, "Mod+Alt+0"],
      ["heading-1", "Heading 1", function () { chain().setHeading({ level: 1 }).run(); }, "Mod+Alt+1"],
      ["heading-2", "Heading 2", function () { chain().setHeading({ level: 2 }).run(); }, "Mod+Alt+2"],
      ["heading-3", "Heading 3", function () { chain().setHeading({ level: 3 }).run(); }, "Mod+Alt+3"],
      ["heading-4", "Heading 4", function () { chain().setHeading({ level: 4 }).run(); }, "Mod+Alt+4"],
      ["heading-5", "Heading 5", function () { chain().setHeading({ level: 5 }).run(); }, "Mod+Alt+5"],
      ["quote", "Quote", function () { chain().toggleBlockquote().run(); }, "Mod+Alt+Q"],
      ["square-code", "Code block", function () { chain().toggleCodeBlock().run(); }, "Mod+Alt+C"],
      "-",
      ["list", "Bulleted list", toggleList("bulletList", "toggleBulletList"), "Mod+Shift+8"],
      ["list-ordered", "Numbered list", toggleList("orderedList", "toggleOrderedList"), "Mod+Shift+7"],
      ["list-checks", "Checklist", toggleList("taskList", "toggleTaskList"), "Mod+Shift+9"],
      "-",
      ["palette", "Colour and highlight", function () { mode = "color"; lastSig = ""; paintContext(); }, "Mod+Shift+H"],
      ["subscript", "Subscript", function () { chain().toggleSubscript().run(); }, "Mod+,"],
      ["superscript", "Superscript", function () { chain().toggleSuperscript().run(); }, "Mod+."],
      ["eraser", "Clear formatting", function () { chain().unsetAllMarks().run(); }],
    ]);
    var marks = group(bubble);
    button(marks, "bold", "Bold (" + shortcut("Mod+B") + ")", function () { chain().toggleBold().run(); }, function () { return editor.isActive("bold"); });
    button(marks, "italic", "Italic (" + shortcut("Mod+I") + ")", function () { chain().toggleItalic().run(); }, function () { return editor.isActive("italic"); });
    button(marks, "underline", "Underline (" + shortcut("Mod+U") + ")", function () { chain().toggleUnderline().run(); }, function () { return editor.isActive("underline"); });
    button(marks, "strikethrough", "Strikethrough (" + shortcut("Mod+Shift+S") + ")", function () { chain().toggleStrike().run(); }, function () { return editor.isActive("strike"); });
    button(marks, "code", "Inline code (" + shortcut("Mod+`") + ")", function () { chain().toggleCode().run(); }, function () { return editor.isActive("code"); });
    var links = group(bubble);
    button(links, "link", "Link to a web page (" + shortcut("Mod+K") + ")", function () { mode = mode === "link" ? null : "link"; lastSig = ""; paintContext(); }, function () { return editor.isActive("link"); });
    button(links, "brackets", "Link to a note or entry", function () {
      chain().run();
      document.execCommand("insertText", false, "[[");
    });
    // Blocks are added from the slash menu in the editor; the editor tells the toolbar about the two that need its helpers.
    editor.view.dom.addEventListener("nb-add-figure", function () { files.click(); });
    editor.view.dom.addEventListener("nb-add-endnote", function () { hooks.insertEndnote(); });
    function topBlock() {
      var $from = editor.state.selection.$from;
      return $from.depth < 1 ? null : { index: $from.index(0), node: $from.node(1), pos: $from.before(1) };
    }

    function moveBlock(step) {
      var at = topBlock();
      var doc = editor.state.doc;
      if (!at || at.index + step < 0 || at.index + step >= doc.childCount) return;
      var other = doc.child(at.index + step);
      var start = at.pos;
      var tr = editor.state.tr;
      if (step < 0) {
        tr.delete(start, start + at.node.nodeSize).insert(start - other.nodeSize, at.node);
        tr.setSelection(editor.state.selection.constructor.near(tr.doc.resolve(start - other.nodeSize + 1)));
      } else {
        tr.insert(start + at.node.nodeSize + other.nodeSize, at.node).delete(start, start + at.node.nodeSize);
        tr.setSelection(editor.state.selection.constructor.near(tr.doc.resolve(start + other.nodeSize + 1)));
      }
      editor.view.dispatch(tr.scrollIntoView());
      editor.view.focus();
    }

    var BLOCK_ACTIONS = [
      ["pilcrow", "Turn into text", function () { onHandle(function () { chain().setParagraph().run(); }); }],
      ["heading-2", "Turn into heading", function () { onHandle(function () { chain().setHeading({ level: 2 }).run(); }); }],
      ["list", "Turn into list", function () { onHandle(function () { chain().toggleBulletList().run(); }); }],
      ["quote", "Turn into quote", function () { onHandle(function () { chain().toggleBlockquote().run(); }); }],
      "-",
      ["arrow-up", "Move up", function () { onHandle(function () { moveBlock(-1); }); }],
      ["arrow-down", "Move down", function () { onHandle(function () { moveBlock(1); }); }],
      ["copy", "Duplicate", function () { onHandle(function () {
        var at = topBlock();
        if (at) chain().insertContentAt(at.pos + at.node.nodeSize, at.node.toJSON()).run();
      }); }],
      ["trash-2", "Delete", function () { onHandle(function () {
        var at = topBlock();
        if (at) chain().deleteRange({ from: at.pos, to: at.pos + at.node.nodeSize }).run();
      }); }],
    ];

    // The handle beside the block under the mouse: + adds a block below it, the grip opens the block's menu.
    var handle = el("div", "nbtb-handle");
    handle.hidden = true;
    var handleBlock = null;
    var plus = button(handle, "plus", "Add a block below", function () { insertBlock(null, null, true); });
    plus.classList.add("nbtb-handle-btn");
    var gripMenu = labelMenu(handle, "grip-vertical", "", BLOCK_ACTIONS);
    mount.parentNode.appendChild(handle);
    function onHandle(run) {
      if (handleBlock) editor.chain().focus().setTextSelection(handleBlock.pos + 1).run();
      run();
    }
    var coarse = window.matchMedia("(pointer: coarse)");
    function placeHandle(event) {
      if (document.querySelector(".multiselect-panel.is-open")) return;
      var box = editor.view.dom.getBoundingClientRect();
      var found = event.pos != null ? { pos: event.pos } : editor.view.posAtCoords({ left: box.left + 8, top: event.clientY });
      if (!found) return;
      var $pos = editor.state.doc.resolve(Math.min(found.pos, editor.state.doc.content.size));
      var index = $pos.index(0);
      if (index >= editor.state.doc.childCount) return;
      var start = 0;
      for (var i = 0; i < index; i++) start += editor.state.doc.child(i).nodeSize;
      var dom = editor.view.nodeDOM(start);
      if (!dom || !dom.getBoundingClientRect) return;
      handleBlock = { index: index, node: editor.state.doc.child(index), pos: start };
      var r = dom.getBoundingClientRect();
      handle.hidden = false;
      var host = mount.parentNode.getBoundingClientRect();
      var line = parseFloat(getComputedStyle(dom).lineHeight) || 24;
      handle.style.left = Math.max(0, box.left - host.left - handle.offsetWidth - 6) + "px";
      handle.style.top = (r.top - host.top + Math.max(0, (Math.min(line, r.height) - 26) / 2)) + "px";
    }
    mount.addEventListener("mousemove", placeHandle);
    // Touch screens have no hover: the handle follows the block the caret is in.
    editor.on("selectionUpdate", function () { if (coarse.matches) placeHandle({ pos: editor.state.selection.from }); });
    mount.addEventListener("mouseleave", function (e) { if (!handle.contains(e.relatedTarget) && !document.querySelector(".multiselect-panel.is-open")) handle.hidden = true; });
    handle.addEventListener("mouseleave", function (e) { if (!mount.contains(e.relatedTarget) && !document.querySelector(".multiselect-panel.is-open")) handle.hidden = true; });

    // The bubble shows over a text selection and follows it; it stays while one of its menus or the link field is open.
    function placeBubble() {
      var sel = editor.state.selection;
      var keep = mode === "link" || mode === "color" || (bubble.contains(document.activeElement)) || !!document.querySelector(".multiselect-panel.is-open");
      var hasText = !sel.empty && editor.state.doc.textBetween(sel.from, sel.to, " ").trim() !== "";
      var show = (hasText && !sel.node && editor.isFocused && !ancestor(["codeBlock"])) || (keep && !bubble.hidden);
      if (!show) { bubble.hidden = true; return; }
      bubble.hidden = false;
      // Measured after layout, from the selection's own box: the bubble sits above the first selected line with a clear gap, or
      // below the last one when there is no room above, and never covers the text it formats.
      var a = editor.view.coordsAtPos(sel.from);
      var b = editor.view.coordsAtPos(sel.to, -1);
      var dom = window.getSelection();
      var rects = dom && dom.rangeCount ? Array.prototype.filter.call(dom.getRangeAt(0).getClientRects(), function (r) { return r.width > 0; }) : [];
      if (rects.length) {
        a = { top: rects[0].top, bottom: rects[0].bottom, left: rects[0].left, right: rects[0].right };
        var last = rects[rects.length - 1];
        b = { top: last.top, bottom: last.bottom, left: last.left, right: last.right };
      }
      var box = bubble.getBoundingClientRect();
      var header = document.querySelector(".page-header-region");
      var floor = (header ? header.getBoundingClientRect().bottom : 0) + 8;
      // On a touch screen the phone's own copy and paste menu sits above the selection, so the bubble goes below it.
      var below = Math.max(a.bottom, b.bottom) + 12;
      var top = coarse.matches ? below : Math.min(a.top, b.top) - box.height - 12;
      if (top < floor) top = below;
      if (coarse.matches && top + box.height > window.innerHeight - 70) top = Math.min(a.top, b.top) - box.height - 12;
      var mid = Math.abs(a.top - b.top) < 4 ? (a.left + b.right) / 2 : a.left + 40;
      var left = mid - box.width / 2;
      bubble.style.left = Math.max(8, Math.min(left, window.innerWidth - box.width - 8)) + "px";
      bubble.style.top = Math.round(top) + "px";
    }
    editor.on("selectionUpdate", placeBubble);
    editor.on("blur", function () { setTimeout(placeBubble, 120); });
    editor.on("focus", placeBubble);
    window.addEventListener("scroll", function () { if (!bubble.hidden) placeBubble(); }, true);
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !bubble.hidden && mode === null) { bubble.hidden = true; } });

    function addImages(list) {
      var picked = Array.prototype.slice.call(list).filter(function (f) { return f.type.indexOf("image/") === 0; });
      if (!picked.length) return;
      Promise.all(picked.map(uploadImage)).then(function (urls) {
        var images = urls.map(function (src) { return { src: src, alt: "" }; });
        var selected = figureNode();
        if (selected) {
          var data = Object.assign({}, selected.attrs.data);
          data.images = (data.images || []).concat(images).slice(0, 12);
          chain().updateAttributes("figure", { data: data }).run();
        } else {
          chain().insertContent({ type: "figure", attrs: { data: { images: images.slice(0, 12), columns: Math.min(images.length, 4), width: 100, caption: "", credit: "", numbered: false } } }).run();
        }
      }, function (err) { toast(err.message); });
    }
    files.addEventListener("change", function () { addImages(files.files); files.value = ""; });
    mount.addEventListener("paste", function (e) {
      var items = (e.clipboardData && e.clipboardData.files) || [];
      if (items.length && Array.prototype.some.call(items, function (f) { return f.type.indexOf("image/") === 0; })) {
        e.preventDefault();
        addImages(items);
      }
    }, true);
    mount.addEventListener("drop", function (e) {
      var dropped = (e.dataTransfer && e.dataTransfer.files) || [];
      if (dropped.length && Array.prototype.some.call(dropped, function (f) { return f.type.indexOf("image/") === 0; })) {
        e.preventDefault();
        addImages(dropped);
      }
    }, true);

    function ancestor(names) {
      var $from = editor.state.selection.$from;
      for (var d = $from.depth; d > 0; d--) {
        var node = $from.node(d);
        if (names.indexOf(node.type.name) !== -1) return node;
      }
      return null;
    }

    function figureNode() {
      var sel = editor.state.selection;
      return sel.node && sel.node.type.name === "figure" ? sel.node : null;
    }

    function swatches(parent, kind, onPick, current) {
      COLORS.forEach(function (color) {
        var b = el("button", "nb-color-swatch", { type: "button", "data-color": color, title: color, "aria-label": color });
        if (color === current) b.classList.add("nb-color-swatch--active");
        b.addEventListener("mousedown", function (e) { e.preventDefault(); });
        b.addEventListener("click", function () { onPick(color); });
        parent.appendChild(b);
      });
    }

    function field(parent, label, value, onInput) {
      var wrap = el("label", "nbtb-field");
      var span = el("span");
      span.textContent = label;
      var input = el("input", "nbtb-input", { type: "text", value: value || "" });
      input.addEventListener("input", function () { onInput(input.value); });
      wrap.appendChild(span);
      wrap.appendChild(input);
      parent.appendChild(wrap);
      return input;
    }

    function paintMode() {
      rowThree.replaceChildren();
      rowThree.hidden = true;
      if (mode === "link") {
        rowThree.hidden = false;
        var url = field(rowThree, "Link", (editor.getAttributes("link").href || ""), function () {});
        var apply = function () {
          var href = url.value.trim();
          if (href) chain().extendMarkRange("link").setLink({ href: href }).run();
          else chain().extendMarkRange("link").unsetLink().run();
          mode = null;
          lastSig = "";
          paintContext();
        };
        url.addEventListener("keydown", function (e) {
          if (e.key === "Enter") { e.preventDefault(); apply(); }
          if (e.key === "Escape") { e.preventDefault(); mode = null; lastSig = ""; paintContext(); editor.view.focus(); }
        });
        ibtn(rowThree, "check", "Apply link", apply);
        ibtn(rowThree, "unlink", "Remove link", function () { chain().extendMarkRange("link").unsetLink().run(); mode = null; lastSig = ""; paintContext(); });
        setTimeout(function () { url.focus(); }, 0);
      } else if (mode === "color") {
        rowThree.hidden = false;
        [["tc", "Text color"], ["hl", "Highlight"]].forEach(function (kind) {
          colorMenu(rowThree, kind[1], undefined, function (color) { chain().setMark("textColor", { class: "nb-" + kind[0] + "-" + color }).run(); });
        });
        ibtn(rowThree, "eraser", "No color", function () { chain().unsetMark("textColor").run(); });
      }
    }

    // Above the block when there is room under the page header, otherwise just inside its top edge.
    // In the Markdown view the bar sits over the block's text there: `notebookBlockbarAnchor` gives its box, or null to hide it.
    function placeBlockbar() {
      var anchor = window.notebookBlockbarAnchor ? window.notebookBlockbarAnchor() : undefined;
      var r;
      if (anchor !== undefined) {
        if (rowTwo.hidden || !anchor) {
          root.hidden = true;
          return;
        }
        root.hidden = false;
        r = anchor;
      } else {
        var away = !editor.isFocused && !root.contains(document.activeElement) && !document.querySelector(".multiselect-panel.is-open");
        if (rowTwo.hidden || away) {
          root.hidden = true;
          return;
        }
        var at = topBlock();
        var sel = editor.state.selection;
        var pos = sel.node && sel.$from.depth === 0 ? sel.from : at ? at.pos : null;
        var dom = pos != null ? editor.view.nodeDOM(pos) : null;
        if (!dom || !dom.getBoundingClientRect) {
          root.hidden = true;
          return;
        }
        root.hidden = false;
        r = dom.getBoundingClientRect();
      }
      var header = document.querySelector(".page-header-rows, .page-header");
      var floor = header ? header.getBoundingClientRect().bottom + 4 : 4;
      var top = r.top - root.offsetHeight - 6;
      if (top < floor) top = Math.min(Math.max(floor, r.top + 4), window.innerHeight - root.offsetHeight - 4);
      root.style.left = Math.max(4, Math.min(r.left, window.innerWidth - root.offsetWidth - 4)) + "px";
      root.style.top = top + "px";
    }
    window.notebookPlaceBlockbar = placeBlockbar;
    window.addEventListener("resize", placeBlockbar);
    editor.on("blur", function () { setTimeout(placeBlockbar, 0); });
    editor.on("focus", placeBlockbar);
    window.addEventListener("scroll", placeBlockbar, true);

    function paintContext() {
      paintContextRows();
      setTimeout(placeBubble, 0);
      placeBlockbar();
      setTimeout(placeBlockbar, 60);
    }

    function paintContextRows() {
      paintMode();
      rowTwo.replaceChildren();
      rowTwo.hidden = true;
      var show = function () { rowTwo.hidden = false; };
      var codeBlock = ancestor(["codeBlock"]);
      if (codeBlock) return;
      var figure = figureNode();
      if (figure) {
        show();
        var data = figure.attrs.data || {};
        var set = function (patch) { chain().updateAttributes("figure", { data: Object.assign({}, data, patch) }).run(); };
        var label = el("span", "nbtb-label");
        label.textContent = "Columns";
        rowTwo.appendChild(label);
        [1, 2, 3, 4].forEach(function (n) { text(rowTwo, String(n), function () { set({ columns: n }); }, (data.columns || 1) === n ? "is-active" : ""); });
        ibtn(rowTwo, "minus", "Narrower", function () { set({ width: Math.max(20, (data.width || 100) - 10) }); });
        ibtn(rowTwo, "plus", "Wider", function () { set({ width: Math.min(100, (data.width || 100) + 10) }); });
        ibtn(rowTwo, "hash", data.numbered ? "Numbered figure" : "Not numbered", function () { set({ numbered: !data.numbered }); }, data.numbered);
        ibtn(rowTwo, "image", "Add pictures", function () { files.click(); });
        field(rowTwo, "Caption", (data.caption || "").replace(/<[^>]+>/g, ""), function (v) { set({ caption: v }); });
        field(rowTwo, "Source", (data.credit || "").replace(/<[^>]+>/g, ""), function (v) { set({ credit: v }); });
        return;
      }
      var callout = ancestor(["callout"]);
      if (callout) {
        show();
        dropdown(rowTwo, "Callout type", Object.keys(CALLOUT_COLORS).map(function (t) { return [t, t.charAt(0).toUpperCase() + t.slice(1)]; }), function (type) {
          chain().updateAttributes("callout", { type: type }).run();
        }).set(callout.attrs.type);
        ibtn(rowTwo, callout.attrs.hideTitle ? "eye-off" : "eye", callout.attrs.hideTitle ? "Show title" : "Hide title", function () { chain().updateAttributes("callout", { hideTitle: !callout.attrs.hideTitle }).run(); });
        return;
      }
      var timeline = ancestor(["timeline"]);
      var quote = ancestor(["blockquote"]);
      if (timeline || quote) {
        show();
        var name = timeline ? "timeline" : "blockquote";
        var node = timeline || quote;
        colorMenu(rowTwo, "Color", node.attrs.color || "", function (color) { chain().updateAttributes(name, { color: color }).run(); }, !!timeline);
        if (quote && !timeline) ibtn(rowTwo, "book-open", "Fill from a book highlight", function () { pickHighlight(); });
        if (quote && !timeline && !quote.lastChild.type.name.match(/quoteCaption/)) {
          ibtn(rowTwo, "message-square-plus", "Add source", function () {
            var $from = editor.state.selection.$from;
            for (var d = $from.depth; d > 0; d--) {
              if ($from.node(d).type.name !== "blockquote") continue;
              var end = $from.end(d);
              chain().insertContentAt(end, { type: "quoteCaption" }).setTextSelection(end + 1).run();
              return;
            }
          });
        }
        if (timeline) {
          var itemDepth = 0;
          for (var td = editor.state.selection.$from.depth; td > 0; td--) if (editor.state.selection.$from.node(td).type.name === "timelineItem") { itemDepth = td; break; }
          var hasDescription = itemDepth && editor.state.selection.$from.node(itemDepth).childCount > 2;
          var detailItems = [{ label: "Date", checked: !!timeline.attrs.showDates, run: function () { chain().updateAttributes("timeline", { showDates: !timeline.attrs.showDates }).run(); } }];
          if (itemDepth) detailItems.push({ label: "Description", checked: !!hasDescription, run: function () { chain().timelineToggleDescription().run(); } });
          checkMenu(rowTwo, "sliders-horizontal", "Details", detailItems);
          var items = group(rowTwo);
          var addEntry = button(items, "plus", "Add a new entry to the timeline", function () { chain().timelineAddItem().run(); });
          addEntry.classList.add("nbtb-labeled");
          addEntry.innerHTML = iconGlyph("plus") + '<span class="nbtb-btn-text">Entry</span>';
          button(items, "list-x", "Delete this entry", function () { chain().timelineDeleteItem().run(); });
          button(items, "arrow-up", "Move this entry up", function () { chain().timelineMoveItem(-1).run(); });
          button(items, "arrow-down", "Move this entry down", function () { chain().timelineMoveItem(1).run(); });
          ibtn(rowTwo, "trash-2", "Delete timeline", function () { chain().deleteNode("timeline").run(); });
        }
        return;
      }
      if (ancestor(["table"])) {
        show();
        labelMenu(rowTwo, "table", "Table", [
          ["between-vertical-start", "Row above", function () { chain().addRowBefore().run(); }],
          ["between-vertical-end", "Row below", function () { chain().addRowAfter().run(); }],
          ["list-x", "Delete row", function () { chain().deleteRow().run(); }],
          "-",
          ["between-horizontal-start", "Column left", function () { chain().addColumnBefore().run(); }],
          ["between-horizontal-end", "Column right", function () { chain().addColumnAfter().run(); }],
          ["square-minus", "Delete column", function () { chain().deleteColumn().run(); }],
          "-",
          ["panel-top", "Header row", function () { chain().toggleHeaderRow().run(); }],
          ["panel-left", "Header column", function () { chain().toggleHeaderColumn().run(); }],
          "-",
          ["trash-2", "Delete table", function () { chain().deleteTable().run(); }],
        ]);
        var alignGroup = group(rowTwo);
        ibtn(alignGroup, "align-left", "Align column left", function () { chain().alignColumn("left").run(); });
        ibtn(alignGroup, "align-center", "Align column center", function () { chain().alignColumn("center").run(); });
        ibtn(alignGroup, "align-right", "Align column right", function () { chain().alignColumn("right").run(); });
      }
    }

    function refresh() {
      buttons.forEach(function (item) { item.b.classList.toggle("is-active", !!item.active()); });
      var value = "paragraph";
      if (editor.isActive("heading")) value = "h" + editor.getAttributes("heading").level;
      else if (editor.isActive("blockquote")) value = "quote";
      else if (editor.isActive("codeBlock")) value = "code";
      blockSelect.set(value);
      if (mode === "link" || document.querySelector(".multiselect-panel.is-open")) return;
      var sel = editor.state.selection;
      var sig = [mode, sel.node ? sel.node.type.name + JSON.stringify(sel.node.attrs) : ""];
      for (var d = sel.$from.depth; d > 0; d--) sig.push(sel.$from.node(d).type.name + JSON.stringify(sel.$from.node(d).attrs) + (sel.$from.node(d).type.name === "timelineItem" ? sel.$from.node(d).childCount : ""));
      sig = sig.join("|");
      if (sig === lastSig) return;
      lastSig = sig;
      paintContext();
    }
    // The context controls follow the other icons; when they would not all fit on the row they start a second row.
    root.appendChild(rowTwo);
    bubble.appendChild(rowThree);
    // On phones only the controls of what the caret is in show; this button brings the rest back.
    editor.view.dom.addEventListener("nb-open-link", function () { mode = "link"; lastSig = ""; paintContext(); });
    editor.on("selectionUpdate", refresh);
    editor.on("transaction", function () { if (!root.contains(document.activeElement)) refresh(); });
    refresh();
  }

  window.NotebookTiptapToolbar = { build: build };
})();
