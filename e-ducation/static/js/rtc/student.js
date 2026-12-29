/* A student keeps a single connection to the teacher and answers the teacher's offers. */
import { STUDENT, TEACHER } from "./tiers.js";
import { createController } from "./controller.js";
import { createMeter } from "./stats.js";
import { applyBuffering, applySending } from "./apply.js";
import { createStillReceiver } from "./stills.js";
import { tuneSdp } from "./tune.js";

export function createStudentLink({ ice, session, localTrack, isScreen, onStream, onTier, onPicture }) {
  let pc = null, conn = null, senders = {}, meter = null, channel = null, incoming = 2;
  const controller = createController();
  let ceiling = 4;
  const stills = createStillReceiver(onPicture);

  async function apply() {
    if (!pc) return;
    // Never send richer than what the teacher's side has found the path can carry.
    const tier = Math.min(controller.tier, Math.max(incoming, 0));
    await applySending(senders.audio, senders.video, STUDENT[tier], isScreen());
    applyBuffering(pc, TEACHER[incoming].jitter);
  }

  const prefer = () => channel?.readyState === "open" && channel.send(JSON.stringify({ type: "prefer", ceiling }));

  function listen(opened) {
    channel = opened;
    channel.binaryType = "arraybuffer";
    channel.onopen = prefer;
    channel.onmessage = ({ data }) => {
      if (typeof data !== "string") return stills.add(data);
      const message = JSON.parse(data);
      if (message.type === "still") stills.start(message);
      if (message.type === "tier") { incoming = message.tier; apply(); onTier(incoming); }
    };
  }

  async function accept(from, data) {
    const fresh = data.conn !== conn;
    if (fresh) {
      pc?.close();
      conn = data.conn;
      pc = new RTCPeerConnection({ iceServers: ice });
      meter = createMeter(pc);
      const stream = new MediaStream();
      const mine = conn;
      pc.onicecandidate = (e) => e.candidate && session.send(from, { conn: mine, candidate: e.candidate.toJSON() });
      pc.ontrack = (e) => { stream.addTrack(e.track); onStream(stream); };
      pc.ondatachannel = (e) => listen(e.channel);
    }
    await pc.setRemoteDescription(tuneSdp(data.sdp));
    if (fresh) for (const t of pc.getTransceivers()) {
      const kind = t.receiver.track.kind;
      t.direction = "sendrecv";
      senders[kind] = t.sender;
      await t.sender.replaceTrack(localTrack(kind));
    }
    await pc.setLocalDescription(await pc.createAnswer());
    session.send(from, { conn, sdp: pc.localDescription.toJSON() });
    await apply();
  }

  const sampler = setInterval(async () => {
    if (pc?.connectionState !== "connected") return;
    const reading = await meter().catch(() => null);
    if (!reading?.heard) return;
    const before = controller.tier;
    if (controller.feed(reading) !== before) apply();
  }, 2000);

  return {
    async update({ signals }) {
      for (const { from, data } of signals) {
        try {
          if (data.sdp) await accept(from, data);
          else if (pc && data.conn === conn) await pc.addIceCandidate(data.candidate);
        } catch (error) { console.warn("signal", error.message); }
      }
    },
    setVideo(track) { senders.video?.replaceTrack(track); apply(); },
    setCeiling(value) { ceiling = value; controller.setCeiling(value); prefer(); apply(); },
    close() { clearInterval(sampler); pc?.close(); },
  };
}
