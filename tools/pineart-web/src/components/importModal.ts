/**
 * The Import window, opened from the avatar menu: a drop zone to drop pictures on or click to choose from, and a
 * button for a whole folder. Whatever is picked or dropped goes on to the upload dialog (uploadDialog.ts) to be tagged.
 */

import { icon } from "../icons";
import { el, openModal, qs, toast, type ModalHandle } from "../ui";

let open: ModalHandle | null = null;

export function closeImportModal(): void {
  open?.close();
}

export function openImportModal(onFiles: (files: File[]) => void): void {
  closeImportModal();
  const modal = openModal({ maxWidth: "460px", title: "Import images", onClose: () => { open = null; } });
  open = modal;

  const fileInput = qs<HTMLInputElement>("#uploadInput");
  const folderInput = qs<HTMLInputElement>("#folderInput");

  const zone = el("div", { class: "upload-zone", role: "button", tabindex: "0", "aria-label": "Choose pictures, or drop pictures and folders here" });
  zone.insertAdjacentHTML("beforeend", icon("upload"));
  const label = el("span", { class: "upload-zone-label" });
  label.textContent = "Drop pictures or folders here, or click to choose";
  const formats = el("span", { class: "upload-zone-formats" });
  formats.textContent = "JPEG, PNG, WebP, GIF";
  zone.append(label, formats);

  zone.addEventListener("click", () => fileInput.click());
  zone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      fileInput.click();
    }
  });
  for (const type of ["dragenter", "dragover"]) {
    zone.addEventListener(type, (event) => {
      event.preventDefault();
      zone.classList.add("is-dragover");
    });
  }
  for (const type of ["dragleave", "drop"]) zone.addEventListener(type, () => zone.classList.remove("is-dragover"));
  zone.addEventListener("drop", (event) => {
    event.preventDefault();
    event.stopPropagation(); // the page's own drop target must not take it as well
    const transfer = event.dataTransfer;
    if (!transfer) return;
    // The folder walk is the web apps' shared one (static/ui/drop.js).
    void CCUI.dropped(transfer, (file) => file.type.startsWith("image/")).then(({ files: pictures, skipped }) => {
      if (skipped) toast(`${skipped} ${skipped === 1 ? "file was" : "files were"} skipped because ${skipped === 1 ? "it is" : "they are"} not ${skipped === 1 ? "a picture" : "pictures"}`);
      if (!pictures.length) {
        toast("No pictures found in what you dropped", "error");
        return;
      }
      onFiles(pictures);
    });
  });

  const folder = el("button", { class: "btn outlined btn-block", type: "button" });
  folder.innerHTML = `${icon("folder", true)} Import a whole folder`;
  folder.addEventListener("click", () => folderInput.click());
  modal.body.append(zone, folder);

  const close = el("button", { class: "btn outlined", type: "button" });
  close.textContent = "Cancel";
  close.addEventListener("click", () => modal.close());
  modal.footer.append(el("div", { class: "spacer" }), close);
}
