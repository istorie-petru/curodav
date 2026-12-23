// A form with big files is sent in parts, because a proxy such as Cloudflare Tunnel refuses a request over 100 MB.
// Every fetch with a FormData body larger than one part goes this way; the server joins the parts (src/uploads.py).
(function () {
  const PART = 32 * 1024 * 1024;
  const native = window.fetch.bind(window);

  function fileBytes(form) {
    let total = 0;
    for (const [, value] of form) if (value instanceof Blob) total += value.size;
    return total;
  }

  function multipart(form, boundary) {
    const quote = (s) => String(s).replace(/\r/g, "%0D").replace(/\n/g, "%0A").replace(/"/g, "%22");
    const pieces = [];
    for (const [name, value] of form) {
      let head = "--" + boundary + '\r\nContent-Disposition: form-data; name="' + quote(name) + '"';
      if (value instanceof Blob) {
        head += '; filename="' + quote(value.name || "blob") + '"\r\nContent-Type: ' + (value.type || "application/octet-stream");
        pieces.push(head + "\r\n\r\n", value, "\r\n");
      } else {
        pieces.push(head + "\r\n\r\n" + String(value).replace(/\r?\n/g, "\r\n") + "\r\n");
      }
    }
    pieces.push("--" + boundary + "--\r\n");
    return new Blob(pieces);
  }

  async function sendPart(url, piece, signal) {
    for (let attempt = 1; ; attempt++) {
      try {
        const response = await native(url, { method: "PUT", body: piece, signal, headers: { "X-Requested-With": "fetch" } });
        if (response.ok || (response.status < 500 && response.status !== 429) || response.status === 507 || attempt === 3) return response;
      } catch (err) {
        if (attempt === 3 || (signal && signal.aborted)) throw err;
      }
      await new Promise((done) => setTimeout(done, attempt * 1500));
    }
  }

  window.fetch = async function (input, init) {
    const form = init && init.body;
    if (!(form instanceof FormData) || fileBytes(form) <= PART) return native(input, init);
    const hex = Array.from(crypto.getRandomValues(new Uint8Array(32)), (b) => (b % 16).toString(16)).join("");
    const id = hex.slice(0, 32);
    const boundary = "curodav" + hex.slice(32);
    const body = multipart(form, boundary);
    // A caller with onprogress shows the progress itself (cd.send).
    const toast = init.onprogress ? null : cd.toast({ title: "Uploading", message: "0%", icon: "upload", progress: 0, persistent: true });
    try {
      for (let at = 0; at < body.size; at += PART) {
        const response = await sendPart("/uploads/parts/" + id + "?offset=" + at, body.slice(at, at + PART), init.signal);
        if (!response.ok) return response;
        const sent = Math.min(1, (at + PART) / body.size);
        if (init.onprogress) init.onprogress(sent);
        if (toast) toast.set({ title: t("Uploading"), message: Math.round(sent * 100) + "%", icon: "upload", progress: sent });
      }
      const headers = new Headers(init.headers);
      headers.set("X-Upload-Id", id);
      headers.set("Content-Type", "multipart/form-data; boundary=" + boundary);
      return await native(input, Object.assign({}, init, { headers, body: "" }));
    } finally {
      if (toast) toast.dismiss();
    }
  };
  window.fetch.inParts = true;
})();
