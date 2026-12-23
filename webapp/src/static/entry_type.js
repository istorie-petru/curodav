// New event's first row, Type (István 2026-12-22): Event, or time for Work, Leisure, Sleep or Transport. Picking a kind turns the
// window into New time with the same day and hours; picking Event there turns it back, bringing the title typed before.
(() => {
  const field = (data, name) => data.get(name) || "";
  document.addEventListener("change", (e) => {
    const input = e.target;
    const form = input && input.form;
    if (!form || !form.closest("#modal-overlay") || !window.cd || !cd.window.swap) return;
    const data = new FormData(form);
    if (form.id === "event-form" && input.name === "entry_type" && input.value && input.value !== "event") {
      const a = field(data, "start_at"), b = field(data, "end_at");
      cd.window.swap(`/calendar/time/new?${new URLSearchParams({ day: a.slice(0, 10), start: a.slice(11, 16), end: b.slice(11, 16), kind: input.value, title: field(data, "title") })}`);
    } else if (form.id === "time-form" && input.name === "kind" && input.value === "event" && form.querySelector('input[name="carry_title"]')) {
      cd.window.swap(`/events/new?${new URLSearchParams({ date: field(data, "day"), start_time: field(data, "start_time"), end_time: field(data, "end_time"), title: field(data, "carry_title") })}`);
    }
  });
})();
