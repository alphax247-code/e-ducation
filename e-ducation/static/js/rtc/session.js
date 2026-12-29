/* One classroom connection: polls the server and passes presence, chat and signals on. */
import { api, post, transient, wait } from "../api.js";

const newId = () => crypto.getRandomValues(new Uint32Array(2)).join("-");

export function createSession(lessonId, peer, handlers) {
  let running = true, after = 0, ack = 0, version = "", people = [], outbox = Promise.resolve(), busyUntil = 0;
  const session = {
    hand: false,
    quality: null,
    /* Signals go out one at a time, in order, and are retried until the server has them. */
    send(to, data) {
      const message = { to, data, id: newId() };
      busyUntil = Date.now() + 10_000;
      outbox = outbox.then(async () => {
        for (let delay = 500; running; delay = Math.min(delay * 2, 6000)) {
          try { return await post(`/lessons/${lessonId}/signal`, message, { timeout: 10_000 }); }
          catch (error) { if (!transient(error)) return; await wait(delay); }
        }
      });
    },
    async run() {
      let failures = 0;
      while (running) {
        try {
          const quality = session.quality?.();
          const snap = await post(`/lessons/${lessonId}/poll`, { peer, after, ack, version, hand: session.hand, quality }, { timeout: 12_000 });
          if (!running) break;
          version = snap.version;
          people = snap.people || people;
          snap.people = people;
          if (snap.signals.length) busyUntil = Date.now() + 10_000;
          await handlers.snapshot(snap);
          if (snap.chat.length) after = snap.chat.at(-1).id;
          if (snap.signals.length) ack = snap.signals.at(-1).id;
          failures = 0;
          handlers.online(true);
        } catch (error) {
          if (!transient(error)) { running = false; handlers.closed(error.message); break; }
          console.warn(error.message);
          failures++;
          handlers.online(false);
        }
        // Brisk while connections are being set up, quiet once settled, patient when offline.
        await wait(failures ? Math.min(1000 * 2 ** failures, 8000) : Date.now() < busyUntil ? 800 : 2500);
      }
    },
    stop() {
      if (!running) return;
      running = false;
      api(`/lessons/${lessonId}/leave`, { data: { peer } }).catch(() => {});
    },
  };
  return session;
}
