/* Puts a tier into effect on live senders and receivers, without renegotiating. */
async function configure(sender, change) {
  if (!sender) return;
  const params = sender.getParameters();
  if (!params.encodings?.length) return; // not negotiated yet; the next pass will apply it
  Object.assign(params.encodings[0], change.encoding);
  if (change.preference) params.degradationPreference = change.preference;
  try { await sender.setParameters(params); } catch (error) { console.warn("setParameters", error.message); }
}

export async function applySending(audioSender, videoSender, profile, isScreen) {
  await configure(audioSender, { encoding: { maxBitrate: profile.audio, priority: "high", networkPriority: "high" } });
  const v = profile.video;
  // Shared screens keep sharpness and give up frames; faces keep motion and give up detail.
  await configure(videoSender, v ? {
    encoding: { active: true, maxBitrate: isScreen ? Math.round(v.maxBitrate * 1.3) : v.maxBitrate,
      scaleResolutionDownBy: isScreen ? Math.max(1, v.scale / 1.5) : v.scale,
      maxFramerate: isScreen ? Math.min(v.fps, 8) : v.fps, priority: "low", networkPriority: "low" },
    preference: isScreen ? "maintain-resolution" : "balanced",
  } : { encoding: { active: false } });
}

export function applyBuffering(pc, milliseconds) {
  for (const receiver of pc.getReceivers()) {
    if ("jitterBufferTarget" in receiver) receiver.jitterBufferTarget = milliseconds;
    else if ("playoutDelayHint" in receiver) receiver.playoutDelayHint = milliseconds / 1000;
  }
}
