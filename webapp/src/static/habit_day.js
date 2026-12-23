(function () {
  let current, float;

  function prettyDate(iso) {
    return window.cd.dates.fmtDay(iso) || iso; // the hub's words for a day: Today, Yesterday, 20 Jan
  }

  // How much was done that day: a small form under the day pressed.
  function open(trigger) {
    if (float && float.isOpen() && current === trigger) { float.close(); return; }
    current = trigger;
    const { h } = cd;
    const unit = trigger.dataset.unit || "";
    const title = prettyDate(trigger.dataset.date) + (unit ? " \u00b7 " + unit : "");
    const input = h("input", { type: "number", name: "value", min: "0", max: "999999", step: "1", inputmode: "numeric", "aria-label": t("Amount") });
    input.value = trigger.dataset.value || trigger.dataset.target || "";
    const panel = h("form", { class: "habit-amount-pop action-menu-panel", role: "dialog", "aria-label": title, onsubmit: onSubmit },
      h("strong", {}, title), h("div", { class: "habit-amount-line" }, input, h("button", { type: "submit", class: "btn primary" }, t("Save"))));
    float = cd.popover({ panel, anchor: trigger, align: "center", gap: 8 });
    input.focus();
    input.select();
  }

  async function onSubmit(e) {
    e.preventDefault();
    if (!current) return;
    const raw = e.target.elements.value.value.trim();
    const value = raw === "" ? current.dataset.target || "1" : raw;
    const body = new FormData();
    body.append("completion_date", current.dataset.date);
    body.append("value", value);
    const inModal = !!current.closest("#modal-overlay");
    try {
      const resp = await fetch(current.dataset.url, { method: "POST", headers: { "X-Requested-With": "fetch" }, body });
      if (!resp.ok) {
        const data = await resp.json().catch(() => ({}));
        throw new Error(data.error || "Could not save that.");
      }
      float.close();
      if (inModal) {
        cd.window.markChangedWith({ type: "task", action: "checkin" });
        await cd.window.refresh();
      } else if (!(window.ccApi && window.ccApi.dispatchChange({ type: "task", action: "checkin" }))) {
        window.location.reload();
      }
    } catch (err) {
      cd.toast({ message: err.message, variant: "error" });
    }
  }

  document.addEventListener("click", (e) => {
    const trigger = e.target.closest && e.target.closest(".habit-amount-trigger");
    if (!trigger) return;
    e.preventDefault();
    open(trigger);
  });

  document.addEventListener("change", (e) => {
    const el = e.target;
    if (!el || !el.closest) return;
    // Dropdown radios are portaled out of the form while open (app.js),
    // so find it through their form="" attribute, not the DOM.
    const form = el.form || el.closest(".habit-task-form");
    if (!form || !form.classList.contains("habit-task-form")) return;
    if (el.name === "habit_kind") form.classList.toggle("is-avoid", el.value === "avoid");
    // Which follow-up field shows next to How often / Daily goal.
    if (el.name === "habit_repeat") form.dataset.repeat = el.value;
    if (el.name === "habit_goal") form.dataset.goal = el.value;
    if (el.name === "habit_days") daysSummary(form);
  });

  const openRows = new Set();
  function setRow(btn, open) {
    const panel = document.getElementById(btn.getAttribute("aria-controls"));
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    if (panel) panel.hidden = !open;
  }
  document.addEventListener("click", (e) => {
    const btn = e.target.closest && e.target.closest(".habit-expand");
    if (!btn) return;
    const uid = btn.closest(".habit-card").dataset.uid;
    const open = btn.getAttribute("aria-expanded") !== "true";
    if (open) openRows.add(uid);
    else openRows.delete(uid);
    setRow(btn, open);
  });
  new MutationObserver(() => {
    if (!openRows.size) return;
    document.querySelectorAll('.habit-expand[aria-expanded="false"]').forEach((btn) => {
      if (openRows.has(btn.closest(".habit-card").dataset.uid)) setRow(btn, true);
    });
  }).observe(document.documentElement, { childList: true, subtree: true });

  // The Days dropdown's trigger reads like habit_view.days_label: "Every
  // day" / "Weekdays" / "Weekends" / "Mon, Wed, Fri" / "Pick days". Runs
  // after app.js's generic "N selected" summary (same change event,
  // registered later) and once per form that appears.
  function daysSummary(form) {
    const summary = form.querySelector(".habit-days-select .ms-summary");
    if (!summary) return;
    const boxes = Array.from(document.querySelectorAll('input[name="habit_days"][form="' + form.id + '"]'));
    const on = boxes.filter((b) => b.checked).map((b) => b.value);
    const set = new Set(on);
    const same = (list) => list.length === on.length && list.every((d) => set.has(d));
    let text;
    if (!on.length) text = "Pick days";
    else if (on.length === 7) text = "Every day";
    else if (same(["MO", "TU", "WE", "TH", "FR"])) text = "Weekdays";
    else if (same(["SA", "SU"])) text = "Weekends";
    else text = boxes.filter((b) => b.checked).map((b) => b.dataset.short).join(", ");
    summary.textContent = text;
  }
  new MutationObserver(() => {
    document.querySelectorAll(".habit-task-form:not([data-days-ready])").forEach((form) => {
      form.dataset.daysReady = "1";
      daysSummary(form);
    });
  }).observe(document.documentElement, { childList: true, subtree: true });
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll(".habit-task-form").forEach(daysSummary);
  });
})();
