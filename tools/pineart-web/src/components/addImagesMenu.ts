/**
 * The hidden file inputs behind the Import window (importModal.ts): picked files and folders go to `onFiles`.
 */

import { qs } from "../ui";

let wired = false;

/**
 * Wires the shared file inputs' `change` events to `onFiles`. Idempotent and
 * safe to call from every trigger's setup — only the first call actually
 * attaches anything.
 */
export function initAddImages(onFiles: (files: File[]) => void): void {
  if (wired) return;
  wired = true;

  const fileInput = qs<HTMLInputElement>("#uploadInput");
  const folderInput = qs<HTMLInputElement>("#folderInput");

  fileInput.addEventListener("change", () => {
    const files = Array.from(fileInput.files ?? []);
    fileInput.value = "";
    onFiles(files);
  });
  folderInput.addEventListener("change", () => {
    // webkitdirectory hands back every file in the folder, including non-images;
    // filtering here avoids sending obvious junk for the server to reject.
    const files = Array.from(folderInput.files ?? []).filter((f) => f.type.startsWith("image/"));
    folderInput.value = "";
    onFiles(files);
  });
}
