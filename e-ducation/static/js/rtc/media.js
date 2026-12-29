/* Camera and microphone, degrading gracefully when either is missing or refused. */
export async function openMedia() {
  for (const wanted of [{ audio: true, video: { width: { ideal: 640 }, height: { ideal: 360 } } }, { audio: true }]) {
    try { return await navigator.mediaDevices.getUserMedia(wanted); } catch { /* try the next option */ }
  }
  return new MediaStream();
}

export const canShareScreen = () => Boolean(navigator.mediaDevices?.getDisplayMedia);

export async function openScreen() {
  const stream = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 12 }, audio: false });
  return stream.getVideoTracks()[0];
}
