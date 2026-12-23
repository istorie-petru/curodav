(function () {
  let open = null; // the popover that is open, or null

  function close(restoreFocus) {
    if (open) open.close(restoreFocus);
  }

  function build(dataEl) {
    const el = document.createElement("div");
    el.className = "cal-popover";
    el.setAttribute("role", "dialog");
    const titleId = "cal-popover-title";
    el.setAttribute("aria-labelledby", titleId);

    const head = document.createElement("div");
    head.className = "cal-popover-head";
    const h = document.createElement("h2");
    h.className = "cal-popover-title";
    h.id = titleId;
    h.tabIndex = -1;
    h.textContent = dataEl.dataset.title || "";
    const x = document.createElement("button");
    x.type = "button";
    x.className = "icon-btn cal-popover-close";
    x.setAttribute("aria-label", t("Close"));
    x.title = t("Close");
    x.textContent = "×";
    x.addEventListener("click", () => close(true));
    head.append(h, x);

    const list = document.createElement("div");
    list.className = "cal-popover-list";
    list.appendChild(dataEl.content.cloneNode(true));
    // Opening a row's modal closes the popover (ui/kit/window.js handles the click).
    list.addEventListener("click", (e) => {
      if (e.target.closest("a[data-modal]")) close(false);
    });

    el.append(head, list);
    if (dataEl.dataset.dayUrl) {
      const foot = document.createElement("div");
      foot.className = "cal-popover-foot";
      const a = document.createElement("a");
      a.href = dataEl.dataset.dayUrl;
      a.className = "cal-popover-day-link";
      a.textContent = t("Open day");
      foot.appendChild(a);
      el.appendChild(foot);
    }
    return el;
  }

  document.addEventListener("click", (e) => {
    const trigger = e.target.closest(".month-more-link");
    if (!trigger) return;
    e.preventDefault();
    if (open && open.anchor === trigger) {
      close(true);
      return;
    }
    const dataEl = trigger.nextElementSibling;
    if (!dataEl || dataEl.tagName !== "TEMPLATE") return;

    const el = build(dataEl);
    // On a phone it is a sheet at the foot of the screen over a dim page; elsewhere it covers the day it belongs to.
    const sheet = window.matchMedia("(max-width:720px)").matches;
    const backdrop = sheet ? cd.h("div", { class: "cal-popover-backdrop" }) : null;
    if (sheet) {
      el.classList.add("is-sheet");
      document.body.append(backdrop);
    }
    const day = (trigger.closest(".month-day-cell") || trigger).getBoundingClientRect();
    open = cd.popover({ panel: el, anchor: trigger, rect: { left: day.left, right: day.right, top: day.top, bottom: day.top }, align: "center", gap: -4,
      onClose: () => { open = null; if (backdrop) backdrop.remove(); } });
    if (sheet) cd.unplace(el);
    const first = el.querySelector(".cal-pop-row") || el.querySelector(".cal-popover-title");
    if (first) first.focus({ preventScroll: true });
  });

  // A calendar change draws the grid under the popover again, so its rows could be out of date.
  document.addEventListener("cc-entity-changed", () => close(false));
  window.addEventListener("resize", () => {
    if (open && !open.panel.classList.contains("is-sheet")) close(false);
  });
})();
