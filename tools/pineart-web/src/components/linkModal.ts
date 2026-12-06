/** Create/edit a link's details — title, address and keyword. The Links page
 * (views/links.ts) is where links are listed and where the preview image is
 * uploaded; this modal only covers the text fields. */

import { api } from "../api";
import type { Link } from "../types";
import { appendModalActions, confirmDialog, el, guard, guardForm, openModal, toast } from "../ui";

export function openLinkModal(link: Link | null, onSaved: () => void): void {
  const modal = openModal({
    className: "link-modal-body",
    maxWidth: "400px",
    title: link ? "Edit link" : "Save a link",
  });

  const nameLabel = el("label");
  nameLabel.textContent = "Title";
  const nameInput = el("input", { type: "text", name: "title" }) as HTMLInputElement;
  nameInput.value = link?.title ?? "";

  const urlLabel = el("label");
  urlLabel.textContent = "Address";
  const urlInput = el("input", { type: "text", name: "url" }) as HTMLInputElement;
  urlInput.value = link?.url ?? "";

  const groupLabel = el("label");
  groupLabel.textContent = "Keyword";
  const groupInput = el("input", {
    type: "text",
    name: "group",
  }) as HTMLInputElement;
  groupInput.value = link?.group_name ?? "";

  const save = el("button", { class: "btn primary" }) as HTMLButtonElement;
  save.textContent = "Save";

  let remove: HTMLElement | undefined;
  if (link) {
    remove = el("button", { class: "delete-link", type: "button" });
    remove.textContent = "Delete";
    remove.addEventListener(
      "click",
      guard(async () => {
        if (!(await confirmDialog(`Delete the "${link.title}" link?`, "Delete"))) return;
        await api.deleteLink(link.id);
        modal.close();
        onSaved();
      }),
    );
  }

  modal.body.append(nameLabel, nameInput, urlLabel, urlInput, groupLabel, groupInput);
  appendModalActions(modal, save, remove);

  save.addEventListener(
    "click",
    guardForm(modal.body, async () => {
      const title = nameInput.value.trim();
      let url = urlInput.value.trim();
      if (!title || !url) {
        toast("A title and an address are needed", "error");
        return;
      }
      // The backend requires an explicit scheme; adding https:// here is
      // friendlier than bouncing a 422 back at someone who typed a bare domain.
      if (!/^https?:\/\//i.test(url)) url = `https://${url}`;

      save.disabled = true;
      const group_name = groupInput.value.trim() || null;
      try {
        if (link) await api.patchLink(link.id, { title, url, group_name });
        else await api.createLink({ title, url, group_name });
        modal.close();
        onSaved();
      } finally {
        save.disabled = false;
      }
    }),
  );

  nameInput.focus();
}
