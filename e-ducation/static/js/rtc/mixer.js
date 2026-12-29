/* Teacher-side audio mixing: each student hears the teacher and every other student, never themself. */
export function createMixer(localStream) {
  const context = new AudioContext();
  context.resume();
  const record = context.createMediaStreamDestination();
  const sources = new Map();
  const outputs = new Map();
  if (localStream.getAudioTracks().length) sources.set("me", context.createMediaStreamSource(localStream));

  function rewire() {
    for (const [id, source] of sources) {
      source.disconnect();
      source.connect(record);
      for (const [target, output] of outputs) if (target !== id) source.connect(output);
    }
  }
  rewire();
  return {
    recordTrack: record.stream.getAudioTracks()[0],
    outputFor(id) {
      if (!outputs.has(id)) { outputs.set(id, context.createMediaStreamDestination()); rewire(); }
      return outputs.get(id).stream.getAudioTracks()[0];
    },
    add(id, track) { sources.get(id)?.disconnect(); sources.set(id, context.createMediaStreamSource(new MediaStream([track]))); rewire(); },
    remove(id) { sources.get(id)?.disconnect(); sources.delete(id); outputs.delete(id); rewire(); },
    close() { context.close(); },
  };
}
