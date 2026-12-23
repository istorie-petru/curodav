(function () {
  "use strict";

  // Storage and Backups were parts of this page until 2026-12-22: an old link to them goes to their own page now
  var moved = { "#storage": "/settings/storage", "#backups": "/settings/backups" }[window.location.hash];
  if (moved && window.location.pathname === "/settings/data-maintenance") {
    window.location.replace(moved);
    return;
  }

  function closest(el, selector) {
    return el && el.closest ? el.closest(selector) : null;
  }

  // ---- Export dialog: live "Includes: N Events, N Tasks, N Contacts" ----
  //
  // Each type radio carries its own server-rendered phrase in
  // data-dm-preview; this composes it with the format's packaging note, so
  // the wording lives in one place (the template).

  function dropdownInputs(root) {
    var choice = root && (root.matches("cd-choice") ? root : root.querySelector("cd-choice"));
    return choice ? choice.options : [];
  }

  function refreshExportHint(scope) {
    var typeRoot = scope.querySelector(".dm-type-select");
    var formatRoot = scope.querySelector(".dm-format-select");
    var typeInput = dropdownInputs(typeRoot).find(function (i) { return i.checked; });
    var formatInput = dropdownInputs(formatRoot).find(function (i) { return i.checked; });
    var hint = scope.querySelector("[data-dm-hint]");
    if (!typeInput || !hint) return;
    var type = typeInput.value;
    var csv = !!formatInput && formatInput.value === "csv";
    var parts = [typeInput.dataset.dmPreview || ""];
    var fixed = { labels: ".json", notes: "a .zip of .md files", finance: "a .zip of .csv files", citations: ".csv", glossary: ".csv" };
    if (fixed[type]) {
      parts.push("always exports as " + fixed[type] + ".");
    } else if (type === "all") {
      parts.push(csv ? "one .zip of spreadsheets." : "one .zip bundle (.ics/.vcf).");
    } else {
      parts.push(csv ? "opens in any spreadsheet app." : "opens in any calendar or contacts app.");
    }
    hint.textContent = parts.filter(Boolean).join(" \u00b7 ");
    if (formatRoot) {
      var labelsPicked = !!fixed[type];
      dropdownInputs(formatRoot).concat(Array.from(formatRoot.querySelectorAll(".ms-trigger"))).forEach(function (el) { el.disabled = labelsPicked; });
      formatRoot.title = labelsPicked ? "This data always exports as " + fixed[type] : "";
    }
  }

  // ---- Import dialog: detection preview -----------------------------------
  //
  // Mirrors routers/export.py's server-side sniff (vCard / iCalendar / this
  // app's own CSV shapes / JSON backup) so the user sees what will happen
  // before submitting -- cheap text scanning, not a real parser: the server
  // is still the authority, this is only the preview.

  function pluralize(n, word) { return n + " " + word + (n === 1 ? "" : "s"); }

  function detectCsv(text) {
    // Same recognition rule as routers/export.py::_csv_kind: only this
    // app's own three export header rows count as CSV.
    var firstLine = (text.split(/\r?\n/, 1)[0] || "").trim();
    if (!firstLine) return null;
    var cells = firstLine.split(",").map(function (c) { return c.trim().toLowerCase(); });
    var shapes = {
      tasks: ["uid", "title", "status", "due", "tags"],
      events: ["uid", "title", "start", "end", "all day", "location", "meeting url", "tags"],
      contacts: ["uid", "name", "organization", "phone", "email", "address", "tags"],
      "finance accounts": ["name", "type", "currency", "opening_balance", "opening_date"],
      "finance transactions": ["date", "description", "account", "type", "amount", "label", "tags", "to_account"],
      citations: ["uid", "type", "title", "authors", "year", "container title", "doi", "url"],
      glossary: ["uid", "term", "definition"]
    };
    var names = Object.keys(shapes);
    for (var i = 0; i < names.length; i++) {
      if (cells.length === shapes[names[i]].length &&
          shapes[names[i]].every(function (h, j) { return h === cells[j]; })) {
        return { kind: "csv", detail: names[i] + ".csv spreadsheet" };
      }
    }
    return null;
  }

  function detect(text) {
    var head = text.replace(/^[\ufeff\s]+/, "").slice(0, 64).toUpperCase();
    var near = text.slice(0, 4096).toUpperCase();
    if (head.indexOf("BEGIN:VCARD") === 0) {
      return { kind: "contacts", detail: pluralize((text.match(/BEGIN:VCARD/g) || []).length, "contact") };
    }
    if (head.indexOf("BEGIN:VCALENDAR") === 0 || near.indexOf("BEGIN:VCALENDAR") !== -1) {
      var events = (text.match(/BEGIN:VEVENT/g) || []).length;
      var tasks = (text.match(/BEGIN:VTODO/g) || []).length;
      return { kind: "ics", detail: pluralize(events, "event") + ", " + pluralize(tasks, "task") };
    }
    var found = detectCsv(text);
    if (found) return found;
    try {
      var data = JSON.parse(text);
      if (data && typeof data === "object" &&
          ["events", "tasks", "contacts", "labels", "object_labels"].some(function (k) { return Array.isArray(data[k]); })) {
        return {
          kind: "json",
          detail: "Full backup (JSON) -- " + pluralize((data.events || []).length, "event") +
            ", " + pluralize((data.tasks || []).length, "task") +
            ", " + pluralize((data.contacts || []).length, "contact"),
        };
      }
    } catch (err) { /* fall through */ }
    return null;
  }

  // The import window's list (static/ui/kit/upload.js) asks about every file put on it.
  function look(e) {
    var file = e.detail.file, lower = file.name.toLowerCase();
    if (/\.(md|markdown|zip)$/.test(lower)) {
      e.detail.say(/\.zip$/.test(lower) ? cd.tr("A zip bundle: notes, spreadsheets and calendars") : cd.tr("A Markdown note"));
      return;
    }
    file.text().then(function (text) {
      var found = detect(text);
      if (found) e.detail.say(found.detail + " (" + found.kind.toUpperCase() + ")");
      else e.detail.refuse(cd.tr("Curodav does not know this file. It reads .ics, .vcf, .md, .zip, its own .csv export and a data.json backup."));
    });
  }

  // ---- Delegated bindings (dialogs inject after load) ---------------------

  document.addEventListener("change", function (e) {
    var t = e.target;
    if (!t.matches) return;
    var exportRoot = document.querySelector("[data-dm-export-root]");
    if (exportRoot && t.matches("input") && closest(t, ".multiselect-panel")) {
      refreshExportHint(exportRoot);
    }
  });

  document.addEventListener("cd-file", function (e) {
    if (closest(e.target, "[data-dm-files]")) look(e);
  });

  document.addEventListener("click", function (e) {
    var btn = closest(e.target, '[data-action="purge-all"]');
    if (!btn) return;
    cd.confirm("Deletes every task, event, contact, tag, habit, and published list. Backups are kept.", { typedConfirm: { matchValue: "DELETE ALL" } }).then((yes) => {
      if (!yes) return;
      fetch("/settings/purge-all", { method: "POST", headers: { "X-Requested-With": "fetch" } })
        .then(function (resp) {
          if (!resp.ok) throw new Error("purge failed");
          window.location.reload(); // also carries a forced re-login if auth is enabled
        })
        .catch(function () {
          cd.toast({ message: "Could not reset the database. Try again.", variant: "error" });
        });
    });
  });

})();
