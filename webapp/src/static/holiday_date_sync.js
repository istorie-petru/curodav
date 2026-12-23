// The holiday form: a first day fills an empty last day, and the other way round.
document.addEventListener("change", (e) => {
  const field = e.target.closest && e.target.closest("#holiday-form cd-date-field");
  if (!field) return;
  const [from, to] = ["date_from", "date_to"].map((name) => field.closest("form").querySelector('input[name="' + name + '"]').closest("cd-date-field"));
  const other = field === from ? to : from;
  if (field.value && !other.value) other.value = field.value;
});
