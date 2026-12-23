// Ctrl+K, or Command+K, opens the find-or-add window on its search box.
document.addEventListener("keydown", (e) => {
  if (!(e.metaKey || e.ctrlKey) || e.key.toLowerCase() !== "k") return;
  e.preventDefault();
  cd.window.open("/quick/add?focus=search");
});
