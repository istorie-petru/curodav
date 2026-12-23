// The note field's window: the chosen type decides which fields show, and an option's look goes into the two hidden inputs its row
// sends (the rows share their names). Adding and removing rows is the kit's (ui/kit/lists.js).
document.addEventListener("change", (e) => {
  const { name, value, form } = e.target;
  if (!name) return;
  if (name === "type" && form) {
    const grid = form.querySelector(".notebook-field-form-grid");
    if (grid) grid.dataset.fieldType = value;
  }
  const look = /^option_(color|icon)_radio__(.+)$/.exec(name);
  const proxy = look && document.getElementById("field-option-" + look[1] + "-proxy-" + look[2]);
  if (proxy) proxy.value = value;
});
