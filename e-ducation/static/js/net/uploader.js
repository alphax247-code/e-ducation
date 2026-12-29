/* Sends recording parts in order, only when the live class can spare the bandwidth. */
import { api, post, transient, wait } from "../api.js";
import * as store from "./store.js";

let running = false;
let mayUpload = () => true;
const listeners = new Set();

export const setUploadGate = (gate) => { mayUpload = gate || (() => true); };
export const onUploadProgress = (listener) => listeners.add(listener);

const metaKey = (id) => `meta:${id}`;
const partKey = (id, seq) => `part:${id}:${String(seq).padStart(7, "0")}`;

export const register = (id) => store.put(metaKey(id), { id, stopped: false });
export async function addPart(id, seq, blob) { await store.put(partKey(id, seq), blob); pump(); }
export async function markStopped(id) { await store.put(metaKey(id), { id, stopped: true }); pump(); }

async function discard(id) {
  for (const key of await store.keys()) if (key === metaKey(id) || key.startsWith(`part:${id}:`)) await store.remove(key);
}

async function step() {
  const keys = (await store.keys()).sort();
  const parts = keys.filter((k) => k.startsWith("part:"));
  listeners.forEach((l) => l(parts.length));
  for (const metaName of keys.filter((k) => k.startsWith("meta:"))) {
    const meta = await store.get(metaName);
    const mine = parts.filter((k) => k.startsWith(`part:${meta.id}:`));
    try {
      if (mine.length) {
        const seq = Number(mine[0].split(":")[2]);
        await api(`/recordings/${meta.id}/chunk?seq=${seq}`, { raw: await store.get(mine[0]) });
        await store.remove(mine[0]);
        return true;
      }
      if (meta.stopped) { await post(`/recordings/${meta.id}/finish`); await store.remove(metaName); return true; }
    } catch (error) {
      if (transient(error)) throw error;
      if (error.status === 401 || error.status === 403) continue; // another account is signed in
      await discard(meta.id);
      listeners.forEach((l) => l(0, error.message));
      return true;
    }
  }
  return false;
}

export async function pump() {
  if (running) return;
  running = true;
  let delay = 2000;
  try {
    for (;;) {
      if (!mayUpload()) { await wait(5000); continue; }
      try { if (!(await step())) break; delay = 2000; }
      catch { await wait(delay); delay = Math.min(delay * 2, 30_000); }
    }
  } finally { running = false; }
}
