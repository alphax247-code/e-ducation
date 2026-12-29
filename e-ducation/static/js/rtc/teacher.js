/* The teacher is the hub: one connection per student, each adapted to that student's network. */
import { TEACHER, SLIDES } from "./tiers.js";
import { createController } from "./controller.js";
import { createMeter } from "./stats.js";
import { applyBuffering, applySending } from "./apply.js";
import { sendStill } from "./stills.js";
import { tuneSdp } from "./tune.js";

const ABSENT_GRACE_MS = 45_000, SAMPLE_MS = 2000;

export function createTeacherHub({ ice, session, mixer, stageTrack, isScreen, stills, onStudent, onGone, onTier }) {
  const links = new Map();
  let ceiling = 4;

  function close(id) {
    const link = links.get(id);
    if (!link) return;
    clearTimeout(link.repairTimer);
    link.pc.close();
    links.delete(id);
    mixer.remove(id);
    onGone(id);
  }

  const tell = (link, message) => link.channel.readyState === "open" && link.channel.send(JSON.stringify(message));

  async function apply(link) {
    const tier = link.controller.tier;
    const profile = TEACHER[tier];
    await applySending(link.audio.sender, link.video.sender, profile, isScreen());
    applyBuffering(link.pc, profile.jitter);
    tell(link, { type: "tier", tier });
    onTier(link.id, tier);
  }

  async function offer(link, restart) {
    if (restart) link.pc.restartIce();
    await link.pc.setLocalDescription(await link.pc.createOffer());
    session.send(link.id, { conn: link.conn, sdp: link.pc.localDescription.toJSON() });
  }

  /* A dropped path is first repaired in place; only after a minute is it rebuilt from scratch. */
  function repair(link) {
    if (links.get(link.id) !== link || link.pc.connectionState === "connected") { link.downSince = null; return; }
    link.downSince ??= Date.now();
    if (Date.now() - link.downSince > 60_000) return close(link.id);
    offer(link, true).catch(console.warn);
    link.repairTimer = setTimeout(() => repair(link), 12_000);
  }

  async function connect(person) {
    const conn = crypto.getRandomValues(new Uint32Array(1))[0].toString(36);
    const pc = new RTCPeerConnection({ iceServers: ice });
    const stream = new MediaStream();
    const audio = pc.addTransceiver("audio", { direction: "sendrecv" });
    const video = pc.addTransceiver("video", { direction: "sendrecv" });
    const channel = pc.createDataChannel("edu");
    const link = { id: person.id, pc, conn, peer: person.peer, audio, video, channel, stream,
      controller: createController({ ceiling }), meter: createMeter(pc), wanted: 4, sample: null, sentStill: 0, sending: false };
    links.set(person.id, link);
    channel.onopen = () => apply(link);
    channel.onmessage = (e) => {
      const message = JSON.parse(e.data);
      if (message.type === "prefer") { link.wanted = Number(message.ceiling); link.controller.setCeiling(Math.min(ceiling, link.wanted)); apply(link); }
    };
    pc.onicecandidate = (e) => e.candidate && session.send(person.id, { conn, candidate: e.candidate.toJSON() });
    pc.ontrack = (e) => {
      stream.addTrack(e.track);
      if (e.track.kind === "audio") mixer.add(person.id, e.track);
      onStudent(person, stream);
    };
    pc.onconnectionstatechange = () => {
      clearTimeout(link.repairTimer);
      if (pc.connectionState === "connected") { link.downSince = null; apply(link); }
      else if (pc.connectionState === "failed") repair(link);
      else if (pc.connectionState === "disconnected") link.repairTimer = setTimeout(() => repair(link), 4000);
    };
    await audio.sender.replaceTrack(mixer.outputFor(person.id));
    await video.sender.replaceTrack(stageTrack());
    await offer(link, false);
  }

  async function sample() {
    for (const link of links.values()) {
      if (link.pc.connectionState !== "connected") continue;
      const reading = await link.meter().catch(() => null);
      if (!reading?.heard) continue;
      const before = link.controller.tier;
      link.controller.feed(reading);
      link.sample = reading;
      if (link.controller.tier !== before) await apply(link);
    }
  }

  function pushStills() {
    for (const link of links.values()) {
      if (!TEACHER[link.controller.tier].stills || link.sending || link.channel.readyState !== "open") continue;
      const still = stills.latest();
      if (!still || still.version === link.sentStill) continue;
      link.sending = true;
      sendStill(link.channel, still, () => link.controller.tier === SLIDES)
        .then((done) => { if (done) link.sentStill = still.version; })
        .catch(console.warn).finally(() => { link.sending = false; });
    }
  }

  const sampler = setInterval(sample, SAMPLE_MS);
  const painter = setInterval(pushStills, 1000);

  return {
    async update({ people, signals }) {
      const students = people.filter((p) => !p.teacher);
      for (const [id, link] of links) {
        const seen = students.find((s) => s.id === id);
        if (seen && seen.peer !== link.peer) close(id);
        else if (seen) link.missingSince = null;
        // A short silence on the server side must not cut media that is still flowing.
        else if (Date.now() - (link.missingSince ??= Date.now()) > ABSENT_GRACE_MS) close(id);
      }
      for (const s of students) if (!links.has(s.id)) await connect(s);
      for (const { from, peer, data } of signals) {
        const link = links.get(from);
        if (!link || link.peer !== peer || link.conn !== data.conn) continue;
        try {
          if (data.sdp) {
            if (link.pc.signalingState !== "have-local-offer") continue;
            await link.pc.setRemoteDescription(tuneSdp(data.sdp));
            await apply(link);
          } else await link.pc.addIceCandidate(data.candidate);
        } catch (error) { console.warn("signal", error.message); }
      }
    },
    showToAll(track) { for (const link of links.values()) { link.video.sender.replaceTrack(track); apply(link); } },
    setCeiling(value) { ceiling = value; for (const link of links.values()) { link.controller.setCeiling(Math.min(value, link.wanted)); apply(link); } },
    report: () => [...links.values()].filter((l) => l.sample).map((l) =>
      ({ user: l.id, tier: l.controller.tier, loss: l.sample.loss, rtt: l.sample.rtt, kbps: l.sample.kbps })),
    healthy: () => [...links.values()].every((l) => l.controller.tier >= 3),
    stream: (id) => links.get(id)?.stream,
    close() { clearInterval(sampler); clearInterval(painter); for (const id of [...links.keys()]) close(id); },
  };
}
