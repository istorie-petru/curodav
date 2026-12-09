// The note's title and its line of properties, both edited in place on the page. The values themselves are edited by
// static/view_inline.js; this keeps the title, draws the line again after a change that alters it, and adds a property.
(function () {
  // Opened from the explorer: Back returns to that very folder, where the explorer puts back what was picked and scrolled.
  try {
    var kept = JSON.parse(sessionStorage.getItem("cc-explorer-kept") || "null");
    var back = document.querySelector(".page-header-narrow-back");
    if (kept && back && kept.url === document.referrer) {
      back.href = kept.url;
      back.setAttribute("aria-label", "Back to " + kept.title);
      back.title = "Back to " + kept.title;
    }
  } catch (e) {}
})();

(function () {
  var title = document.getElementById("nb-title");
  if (!title) return;
  var url = title.getAttribute("data-url");
  var saved = title.value;
  var editor = null;
  document.addEventListener("notebook-editor-ready", function (e) { editor = e.detail.editor; });

  function fail(message) {
    if (window.ccToast) window.ccToast({ message: message || "Could not save that change", variant: "error" });
  }

  function post(field, value) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ field: field, value: value }) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (b) { if (!r.ok) throw new Error(b.error); return b; }); });
  }

  function saveTitle() {
    var text = title.value.trim();
    if (!text) { title.value = saved; return; }
    if (text === saved) return;
    post("title", text).then(function () {
      saved = text;
      document.title = document.title.replace(/^[^-]*?(?= - |$)/, text);
      var mount = document.getElementById("notebook-editor");
      if (mount) mount.setAttribute("data-title", text);
      refresh();
    }).catch(function (err) { fail(err.message); title.value = saved; });
  }

  title.addEventListener("change", saveTitle);
  title.addEventListener("keydown", function (e) {
    if (e.key === "Enter") {
      e.preventDefault();
      saveTitle();
      if (editor) editor.chain().focus("start").run();
    } else if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      title.value = saved;
      title.blur();
    }
  });

  function refresh() {
    var line = document.getElementById("nb-props");
    if (!line) return;
    fetch(line.getAttribute("data-props-url"), { headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { if (!r.ok) throw new Error(); return r.text(); })
      .then(function (html) {
        var now = document.getElementById("nb-props");
        if (now && !now.querySelector(".is-editing")) now.outerHTML = html;
      })
      .catch(function () {});
  }

  // Space, kind and the properties change what the line offers (the tags of the space, the chips), so it is drawn again.
  document.addEventListener("cc-vi-saved", function (e) {
    var d = e.detail || {};
    if (d.url !== url) return;
    if (d.field === "space" || d.field === "kind" || d.field.indexOf("prop:") === 0) setTimeout(refresh, 0);
  });

  // A property picked or typed in "+ Property" becomes a chip whose value is edited at once; an empty value adds nothing.
  function addProperty(key) {
    key = (key || "").trim();
    var line = document.getElementById("nb-props");
    if (!key || !line) return;
    var found = Array.prototype.find.call(line.querySelectorAll(".nb-prop[data-prop-key]"), function (c) {
      return c.getAttribute("data-prop-key").toLowerCase() === key.toLowerCase();
    });
    if (!found) {
      found = document.createElement("span");
      found.className = "nb-prop";
      found.setAttribute("data-prop-key", key);
      var k = document.createElement("span");
      k.className = "nb-prop-k";
      k.textContent = key;
      var host = document.createElement("span");
      host.className = "vi-v vi-editable nb-prop-v";
      host.setAttribute("data-vi-field", "prop:" + key);
      host.setAttribute("data-vi-url", url);
      host.setAttribute("data-vi-empty", "None");
      host.setAttribute("tabindex", "0");
      host.setAttribute("role", "button");
      host.setAttribute("aria-label", "Edit " + key.toLowerCase());
      host.innerHTML = '<span class="vi-display"><span class="vi-empty">None</span></span>';
      var tpl = document.createElement("template");
      tpl.className = "vi-editor";
      tpl.content.appendChild(document.getElementById("nb-prop-new").content.cloneNode(true));
      tpl.content.querySelector("input").setAttribute("aria-label", key);
      host.appendChild(tpl);
      found.appendChild(k);
      found.appendChild(host);
      line.insertBefore(found, line.querySelector(".nb-prop-add"));
    }
    var target = found.querySelector(".vi-editable");
    setTimeout(function () { target.click(); }, 0);
  }

  // The name box takes the typing as soon as the list opens.
  document.addEventListener("click", function (e) {
    if (!(e.target.closest && e.target.closest(".nb-addprop .multiselect-trigger"))) return;
    setTimeout(function () {
      var box = document.querySelector('.multiselect-panel.is-open input[name="nb-addprop_new"]');
      if (box) box.focus();
    }, 0);
  });

  document.addEventListener("change", function (e) {
    if (e.target.name !== "nb-addprop" || !e.target.checked) return;
    var key = e.target.value;
    e.target.checked = false;
    addProperty(key);
  });
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Enter" || e.target.name !== "nb-addprop_new") return;
    e.preventDefault();
    e.stopImmediatePropagation();
    var key = e.target.value;
    e.target.value = "";
    e.target.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    addProperty(key);
  }, true);
})();
