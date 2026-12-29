/* "Slides" mode: crisp snapshots of the stage, sent only when it changes, at a trickle. */
const PART = 3000, EVERY_MS = 300; // about 80 kbit/s at most

export function createStillSource(video, isScreen) {
  const thumb = Object.assign(document.createElement("canvas"), { width: 48, height: 27 });
  const small = thumb.getContext("2d", { willReadFrequently: true });
  const full = document.createElement("canvas");
  let previous = null, current = null, takenAt = 0, version = 0, busy = false;

  function changed() {
    small.drawImage(video, 0, 0, 48, 27);
    const pixels = small.getImageData(0, 0, 48, 27).data;
    let moved = 0;
    if (previous) for (let i = 0; i < pixels.length; i += 4) if (Math.abs(pixels[i + 1] - previous[i + 1]) > 24) moved++;
    const result = !previous || moved > 6;
    if (result) previous = pixels;
    return result;
  }

  return {
    latest() {
      const age = performance.now() - takenAt;
      if (!busy && video.videoWidth && age > (isScreen() ? 2000 : 6000) && (changed() || age > 30_000)) {
        busy = true;
        takenAt = performance.now();
        const width = Math.min(video.videoWidth, isScreen() ? 1024 : 480);
        full.width = width;
        full.height = Math.round((width * video.videoHeight) / video.videoWidth);
        full.getContext("2d").drawImage(video, 0, 0, full.width, full.height);
        full.toBlob(async (blob) => {
          if (blob) current = { version: ++version, bytes: await blob.arrayBuffer(), type: blob.type };
          busy = false;
        }, "image/webp", isScreen() ? 0.55 : 0.4);
      }
      return current;
    },
  };
}

/* Sends one picture in small parts, so it never crowds out the voice. */
export async function sendStill(channel, still, stillWanted) {
  channel.send(JSON.stringify({ type: "still", size: still.bytes.byteLength, mime: still.type }));
  for (let at = 0; at < still.bytes.byteLength; at += PART) {
    if (channel.readyState !== "open" || !stillWanted()) return false;
    while (channel.bufferedAmount > PART * 2) await new Promise((r) => setTimeout(r, EVERY_MS));
    channel.send(still.bytes.slice(at, at + PART));
    await new Promise((r) => setTimeout(r, EVERY_MS));
  }
  return true;
}

export function createStillReceiver(onPicture) {
  let header = null, parts = [], have = 0;
  return {
    start(message) { header = message; parts = []; have = 0; },
    add(buffer) {
      if (!header || header.size > 2_000_000) return;
      parts.push(buffer);
      have += buffer.byteLength;
      if (have >= header.size) { onPicture(new Blob(parts, { type: header.mime })); header = null; }
    },
  };
}
