/* Records the stage and class audio on the teacher's device; parts upload as bandwidth allows. */
import { post } from "../api.js";
import { addPart, markStopped, register } from "../net/uploader.js";

export async function startRecording(lessonId, stageVideo, audioTrack) {
  if (!window.MediaRecorder) throw new Error("This browser cannot record. Use a recent Chrome, Edge or Firefox.");
  const { id } = await post(`/lessons/${lessonId}/recordings`);
  await register(id);
  const canvas = Object.assign(document.createElement("canvas"), { width: 640, height: 360 });
  const paint = canvas.getContext("2d");
  const draw = () => {
    paint.fillStyle = "#000";
    paint.fillRect(0, 0, canvas.width, canvas.height);
    const { videoWidth: w, videoHeight: h } = stageVideo;
    if (!w) return;
    const scale = Math.min(canvas.width / w, canvas.height / h);
    paint.drawImage(stageVideo, (canvas.width - w * scale) / 2, (canvas.height - h * scale) / 2, w * scale, h * scale);
  };
  /* A worker keeps frames coming while the teacher's tab is in the background (screen sharing). */
  const ticker = new Worker(URL.createObjectURL(new Blob(["setInterval(()=>postMessage(0),100)"], { type: "text/javascript" })));
  ticker.onmessage = draw;
  draw();
  const stream = new MediaStream([...canvas.captureStream(10).getVideoTracks(), audioTrack.clone()]);
  const type = ["video/webm;codecs=vp8,opus", "video/webm"].find((t) => MediaRecorder.isTypeSupported(t));
  const recorder = new MediaRecorder(stream, { mimeType: type, videoBitsPerSecond: 220_000, audioBitsPerSecond: 24_000 });
  let seq = 0, saving = Promise.resolve();
  recorder.ondataavailable = (e) => {
    if (!e.data.size) return;
    const number = seq++;
    saving = saving.then(() => addPart(id, number, e.data));
  };
  recorder.start(4000);

  return {
    async stop() {
      if (recorder.state !== "inactive") await new Promise((done) => { recorder.onstop = done; recorder.stop(); });
      await saving;
      ticker.terminate();
      stream.getTracks().forEach((t) => t.stop());
      await markStopped(id);
      post(`/recordings/${id}/stopped`).catch(() => {});
    },
  };
}
