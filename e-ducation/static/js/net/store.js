/* Recording parts wait on the device (IndexedDB), or in memory if that is unavailable. */
const memory = new Map();
let opened;

function database() {
  return (opened ??= new Promise((resolve) => {
    try {
      const request = indexedDB.open("education-recordings", 1);
      request.onupgradeneeded = () => request.result.createObjectStore("items");
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => resolve(null);
    } catch { resolve(null); }
  }));
}

async function run(mode, action) {
  const db = await database();
  if (!db) return null;
  return new Promise((resolve, reject) => {
    const request = action(db.transaction("items", mode).objectStore("items"));
    request.onsuccess = () => resolve({ value: request.result });
    request.onerror = () => reject(request.error);
  });
}

export async function put(key, value) {
  try { if (await run("readwrite", (s) => s.put(value, key))) return; } catch { /* storage full: use memory */ }
  memory.set(key, value);
}
export async function get(key) {
  return memory.get(key) ?? (await run("readonly", (s) => s.get(key)))?.value;
}
export async function remove(key) {
  memory.delete(key);
  await run("readwrite", (s) => s.delete(key));
}
export async function keys() {
  const stored = (await run("readonly", (s) => s.getAllKeys()))?.value || [];
  return [...new Set([...stored, ...memory.keys()])];
}
