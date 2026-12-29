import { t } from "../i18n.js";
/* Attendance register and recording playback. */
import { api, post } from "../api.js";
import { offlineButton, saved } from "../offline.js";
import { credits, dateTime } from "../state.js";
import { act, attempt, h, table } from "../ui.js";

export async function register(id) {
  const data = await api(`/lessons/${id}/attendance`);
  const marks = ["", "present", "partial", "absent", "excused"];
  return h("div", null, h("h1", null, "Attendance"),
    h("p", null, t("{title}, {when}. Time is measured automatically; {n} minutes makes a lesson billable.", { title: data.lesson.title, when: dateTime(data.lesson.starts_at), n: Math.ceil(data.needed_seconds / 60) })),
    h("p", { className: "hint" }, "Correcting a mark updates the register only. It never changes what a student pays."),
    data.students.length ? table(["Student", "Minutes in class", "Payment", "Mark"], data.students.map((s) => {
      const select = h("select", { "aria-label": "Mark for " + s.name }, marks.map((m) => h("option", { value: m }, m || "Not marked")));
      select.value = s.attendance || "";
      select.addEventListener("change", () => select.value && attempt(() => post(`/lessons/${id}/attendance`, { user_id: s.user_id, attendance: select.value }), "Mark saved."));
      return [s.name, Math.floor(s.seconds / 60), { held: "Credits on hold", charged: "Charged", released: "Not charged" }[s.status] || s.status, select];
    })) : h("p", { className: "empty" }, "Nobody has reserved a seat."),
    h("p", null, h("a", { href: "#/course/" + data.lesson.course_id }, "Back to the course")));
}

export async function watch(id) {
  const info = await api("/recordings/" + id);
  const src = `/api/recordings/${id}/video`;
  const local = info.allowed ? await saved(src) : null;
  return h("div", null, h("h1", null, "Recording: " + info.title),
    info.allowed ? [h("video", { className: "player", controls: true, playsInline: true, src: local || src }), offlineButton(src)]
      : h("div", { className: "sheet" }, h("p", null, t("You did not pay for this lesson. Unlock the recording for {c} credits.", { c: credits(info.price) })),
        act("Unlock recording", () => post(`/recordings/${id}/unlock`), "Recording unlocked.")));
}
