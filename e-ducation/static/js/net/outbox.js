/* Keeps the newest value for each key and keeps trying until the server has it. */
import { post, transient, wait } from "../api.js";

export function createOutbox(onState) {
  const pending = new Map();
  let draining = null, stopped = false, failure = null;

  async function drain() {
    let delay = 1000;
    while (pending.size && !stopped) {
      const [path, data] = pending.entries().next().value;
      try {
        await post(path, data);
        if (pending.get(path) === data) pending.delete(path);
        delay = 1000;
        onState(pending.size ? "Saving…" : "All answers saved.");
      } catch (error) {
        if (!transient(error)) { pending.delete(path); failure = error; onState(error.message); continue; }
        onState("Waiting for connection. Keep this page open; your answers will be sent.");
        await wait(delay);
        delay = Math.min(delay * 2, 8000);
      }
    }
  }
  const start = () => (draining ??= drain().finally(() => { draining = null; }));

  return {
    put(path, data) { pending.set(path, data); onState("Saving…"); start(); },
    async flush() {
      failure = null;
      while (pending.size && !stopped) await start();
      if (failure) throw failure;
    },
    stop() { stopped = true; },
  };
}
