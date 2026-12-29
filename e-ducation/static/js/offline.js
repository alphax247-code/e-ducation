import { h, toast } from "./ui.js";
import { post } from "./api.js";
import { t } from "./i18n.js";

/* Offline banner, saved media and a small outbox for forum posts (they carry a nonce, so a replay never posts twice). */
const MEDIA = "edu-media", BOX = "edu.outbox";

export function start() {
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  const bar = h("div", { className: "offline", role: "status", hidden: true }, t("You are offline. Saved lessons and the last pages you opened still work."));
  document.body.prepend(bar);
  const sync = () => { bar.hidden = navigator.onLine; if (navigator.onLine) flush(); };
  addEventListener("online", sync); addEventListener("offline", sync); sync();
}

export const forgetPrivate = () => { navigator.serviceWorker?.controller?.postMessage("clear"); caches?.delete(MEDIA).catch(() => {}); try { localStorage.removeItem(BOX); } catch {} };

/* ---- saved media ---- */
export async function saved(url) {
  try { const r = await (await caches.open(MEDIA)).match(url); return r ? URL.createObjectURL(await r.blob()) : null; } catch { return null; }
}
export async function save(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(t("Could not save this for offline use."));
  await (await caches.open(MEDIA)).put(url, r);
}
export async function unsave(url) { try { await (await caches.open(MEDIA)).delete(url); } catch {} }

/* A button that saves or removes one file for offline use. */
export function offlineButton(url, onChange) {
  const b = h("button", { type: "button", className: "button ghost" }, t("Save for offline"));
  const paint = async () => { b.textContent = (await saved(url)) ? t("Remove offline copy") : t("Save for offline"); };
  b.addEventListener("click", async () => {
    b.disabled = true;
    try { if (await saved(url)) await unsave(url); else { toast(t("Saving…")); await save(url); toast(t("Saved for offline use.")); } onChange?.(); }
    catch (e) { toast(e.message, true); }
    b.disabled = false; paint();
  });
  paint();
  return b;
}

/* ---- outbox ---- */
const read = () => { try { return JSON.parse(localStorage.getItem(BOX) || "[]"); } catch { return []; } };
const write = (l) => { try { localStorage.setItem(BOX, JSON.stringify(l)); } catch {} };
export const queued = () => read().length;
export function queue(path, data) { write([...read(), { path, data }]); toast(t("You are offline. Your post will be sent when you reconnect.")); }
export async function flush() {
  for (const item of read()) {
    try { await post(item.path, item.data); } catch (e) { if (!e.status) return; }    // still offline: keep the rest
    write(read().filter((x) => x !== item && JSON.stringify(x) !== JSON.stringify(item)));
  }
}
