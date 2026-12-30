/**
 * Copying a key: the Clipboard API where the page may use it (https, localhost), else the older copy command, which also works on plain
 * http. The button says "Copied" only when one of them worked.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
function copyFallback(text: string): boolean {
  try {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    // kept out of session recordings, as the key on the page is
    area.setAttribute("data-hj-suppress", "");
    area.className = "nls_protected";
    Object.assign(area.style, { position: "fixed", top: "-1000px", opacity: "0" });
    document.body.appendChild(area);
    area.select();
    area.setSelectionRange(0, text.length); // iOS needs an explicit range
    const ok = document.execCommand("copy");
    area.remove();
    return ok;
  } catch {
    return false;
  }
}

/** False when the browser refused the copy (e.g. on a plain-http page, where a copy after a request doesn't count as the tap). */
export async function copyText(text: string): Promise<boolean> {
  if (!navigator.clipboard || window.isSecureContext === false) return copyFallback(text);
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return copyFallback(text);
  }
}

/** A ClipboardItem that waits for its text, or null in a browser that refuses a promise there. */
function pendingItem(value: Promise<string>): ClipboardItem | null {
  if (window.isSecureContext === false || typeof ClipboardItem === "undefined" || !navigator.clipboard?.write) return null;
  const blob = value.then((v) => new Blob([v], { type: "text/plain" }));
  blob.catch(() => {}); // a failed fetch leaves no unhandled rejection; the caller handles it
  try {
    return new ClipboardItem({ "text/plain": blob });
  } catch {
    return null;
  }
}

/**
 * Copies a value that has to be fetched first. Where supported the clipboard write starts inside the tap and waits for the value, so
 * Safari allows it; elsewhere it copies once the value arrives. Rejects when the value can't be fetched.
 */
export async function copyFetched(value: Promise<string>): Promise<boolean> {
  const item = pendingItem(value);
  if (item) {
    try {
      await navigator.clipboard.write([item]);
      return true;
    } catch {
      /* copy it as text once it arrives */
    }
  }
  return copyText(await value);
}
