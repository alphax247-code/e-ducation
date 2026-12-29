import { t } from "../i18n.js";
/* The live classroom screen. */
import { post, transient, wait } from "../api.js";
import { setUploadGate } from "../net/uploader.js";
import { CHOICES, NAMES, AUDIO_ONLY, SLIDES } from "../rtc/tiers.js";
import { createStillSource } from "../rtc/stills.js";
import { openMedia, openScreen, canShareScreen } from "../rtc/media.js";
import { createMixer } from "../rtc/mixer.js";
import { createSession } from "../rtc/session.js";
import { createTeacherHub } from "../rtc/teacher.js";
import { createStudentLink } from "../rtc/student.js";
import { startRecording } from "../rtc/recorder.js";
import { attempt, button, field, form, h, toast } from "../ui.js";

const video = (props) => h("video", { autoplay: true, playsInline: true, ...props });
const show = (el, stream) => { if (el.srcObject !== stream) el.srcObject = stream; el.play().catch(() => {}); };

export function classroom(lessonId) {
  const page = h("div", null, h("h1", null, "Classroom"),
    h("p", null, "Your browser will ask to use the camera and microphone. You can switch either off once inside."),
    h("p", { className: "hint" }, "Teachers may record lessons. A red notice shows whenever recording is on."),
    button("Enter the classroom", () => attempt(() => enter(lessonId, page))));
  return page;
}

async function enter(lessonId, page) {
  const info = await post(`/lessons/${lessonId}/join`);
  const local = await openMedia();
  const camera = () => local.getVideoTracks()[0] || null;
  const mic = () => local.getAudioTracks()[0] || null;
  const stage = video({ className: "stage", muted: info.teacher });
  const self = video({ className: "self", muted: true });
  const tiles = h("div", { className: "tiles" });
  const roster = h("ul", { className: "rows" });
  const chat = h("div", { className: "chat", "aria-live": "polite" });
  const status = h("p", { role: "status" }, info.teacher ? "You are teaching." : "Waiting for the teacher.");
  const recording = h("p", { className: "rec", hidden: true }, "● This lesson is being recorded");
  const controls = h("div", { className: "actions" });
  const picture = h("img", { className: "stage still", alt: "Latest picture from the teacher", hidden: true });
  const signal = h("p", { className: "hint", role: "status" });

  let screen = null, spotlight = null, recorder = null, link, hub, mixer;

  const toggle = (label, track) => track() && button(label, (el) => {
    track().enabled = !track().enabled;
    el.setAttribute("aria-pressed", String(!track().enabled));
    el.textContent = track().enabled ? label : label + " (off)";
  }, "plain");

  const stageTrack = () => (spotlight != null && hub?.stream(spotlight)?.getVideoTracks()[0]) || screen || camera();
  function updateStage() {
    const track = stageTrack();
    hub?.showToAll(track);
    show(stage, new MediaStream(track ? [track] : []));
  }

  async function toggleScreen(el) {
    const stop = () => {
      screen?.stop(); screen = null;
      el.textContent = "Share screen";
      info.teacher ? updateStage() : link.setVideo(camera());
      if (!info.teacher) show(self, local);
    };
    if (screen) return stop();
    try { screen = await openScreen(); } catch { return toast("Screen sharing was not started.", true); }
    screen.onended = stop;
    el.textContent = "Stop sharing";
    if (info.teacher) { spotlight = null; updateStage(); }
    else { link.setVideo(screen); show(self, new MediaStream([screen])); }
  }

  const session = createSession(lessonId, info.peer, {
    online: (ok) => { if (!ok) status.textContent = "Weak connection. Reconnecting without leaving class…"; },
    closed: (message) => { shutdown(); status.textContent = message; recording.hidden = true; controls.replaceChildren(h("a", { className: "button", href: "#/" }, "Back to today")); },
    snapshot: async (snap) => {
      await (hub || link).update(snap);
      const others = snap.people.filter((p) => !p.teacher);
      const teacherHere = snap.people.some((p) => p.teacher);
      status.textContent = info.teacher ? t("You are teaching. {n} student(s) in class.", { n: others.length }) : teacherHere ? t("Class in session.") : t("Waiting for the teacher.");
      recording.hidden = !snap.recording;
      roster.replaceChildren(...snap.people.map((p) => h("li", null,
        h("span", null, p.name, p.teacher && " (teacher)", " ", p.hand && h("span", { className: "tag" }, "Hand up")))));
      for (const m of snap.chat) chat.append(h("p", null, h("strong", null, m.name + ": "), m.body));
      if (snap.chat.length) chat.scrollTop = chat.scrollHeight;
    },
  });

  if (info.teacher) {
    mixer = createMixer(local);
    hub = createTeacherHub({
      ice: info.ice, session, mixer, stageTrack,
      isScreen: () => Boolean(screen) && spotlight == null,
      stills: createStillSource(stage, () => Boolean(screen) && spotlight == null),
      onTier: (id, tier) => { const label = tiles.querySelector(`[data-id="${id}"] .tier`); if (label) label.textContent = NAMES[tier]; },
      onStudent: (person, stream) => {
        let tile = tiles.querySelector(`[data-id="${person.id}"]`);
        if (!tile) {
          tile = h("div", { className: "tile", "data-id": person.id }, video({}), h("div", null, person.name), h("div", { className: "hint tier" }, "Measuring…"),
            button("Put on stage", () => { spotlight = spotlight === person.id ? null : person.id; updateStage(); }, "plain"));
          tiles.append(tile);
        }
        show(tile.querySelector("video"), stream);
        if (spotlight === person.id) updateStage();
      },
      onGone: (id) => { tiles.querySelector(`[data-id="${id}"]`)?.remove(); if (spotlight === id) { spotlight = null; updateStage(); } },
    });
  } else {
    let address = null;
    link = createStudentLink({
      ice: info.ice, session, localTrack: (kind) => (kind === "audio" ? mic() : screen || camera()),
      isScreen: () => Boolean(screen), onStream: (s) => show(stage, s),
      onTier: (tier) => {
        signal.textContent = "Receiving: " + NAMES[tier] + (tier === SLIDES ? ". Pictures refresh as the board changes." : tier === AUDIO_ONLY ? ". Sound is kept first." : "");
        // The video element keeps playing the sound while a still picture covers it.
        picture.hidden = tier !== SLIDES || !picture.src;
        stage.classList.toggle("muted-picture", tier <= SLIDES);
      },
      onPicture: (blob) => {
        if (address) URL.revokeObjectURL(address);
        picture.src = address = URL.createObjectURL(blob);
        picture.hidden = !stage.classList.contains("muted-picture");
      },
    });
    session.quality = null;
  }

  if (info.teacher) {
    let reported = 0;
    session.quality = () => { if (Date.now() - reported < 15_000) return undefined; reported = Date.now(); return hub.report(); };
    setUploadGate(() => !hub || hub.healthy());
  }
  const quality = field(info.teacher ? "Class video quality" : "My connection", "quality", { options: CHOICES });
  quality.className = "quality";
  quality.addEventListener("change", (e) => (hub || link).setCeiling(Number(e.target.value)));

  async function stopRecording() {
    const current = recorder;
    recorder = null;
    await current?.stop();
  }

  controls.append(...[
    toggle("Microphone", mic), toggle("Camera", camera),
    canShareScreen() && button("Share screen", toggleScreen, "plain"),
    !info.teacher && button("Raise hand", (el) => { session.hand = !session.hand; el.setAttribute("aria-pressed", String(session.hand)); }, "plain"),
    info.teacher && button("Start recording", (el) => attempt(async () => {
      if (recorder) { await stopRecording(); el.textContent = "Start recording"; toast("Recording saved."); }
      else { recorder = await startRecording(lessonId, stage, mixer.recordTrack); el.textContent = "Stop recording"; }
    }), "plain"),
    info.teacher && button("End lesson", () => attempt(async () => {
      if (!confirm("End the lesson for everyone and settle payments?")) return;
      await stopRecording();
      await post(`/lessons/${lessonId}/end`);
      location.hash = "#/register/" + lessonId;
    }), "danger"),
    h("a", { href: "#/" }, "Leave"),
  ].filter(Boolean));

  const message = form([field("Message", "body", { required: true, maxLength: 1000, autocomplete: "off" })], "Send",
    async (data, el) => {
      const message = { ...data, nonce: String(crypto.getRandomValues(new Uint32Array(2))) };
      for (let tries = 1; ; tries++) {
        try { await post(`/lessons/${lessonId}/chat`, message); break; }
        catch (error) { if (!transient(error) || tries >= 6) throw error; await wait(tries * 1000); }
      }
      el.reset();
    });

  page.replaceChildren(h("h1", null, info.title), status, recording,
    h("div", { className: "room" },
      h("div", null, h("div", { className: "screen" }, stage, picture), signal, controls, quality, info.teacher ? tiles : h("div", null, h("p", { className: "hint" }, "Your picture"), self)),
      h("aside", null, h("h3", null, "In class"), roster, h("h3", null, "Chat"), chat, message)));

  if (info.teacher) updateStage(); else show(self, local);

  let closed = false;
  function shutdown() {
    if (closed) return;
    closed = true;
    session.stop();
    stopRecording().catch(console.warn);
    setUploadGate(null);
    hub?.close();
    link?.close();
    mixer?.close();
    screen?.stop();
    local.getTracks().forEach((t) => t.stop());
  }
  page.cleanup = shutdown;
  /* The page was already mounted before entering, so hand the router our cleanup directly. */
  addEventListener("hashchange", shutdown, { once: true });
  addEventListener("edu:refresh", shutdown, { once: true });
  session.run();
}
