import { claimButton } from "./account.js";
import { api, post } from "../api.js";
import { state, credits, dateTime } from "../state.js";
import { t } from "../i18n.js";
import { act, field, form, h, refresh, rows, table, toast, who } from "../ui.js";
import { schedulerForm } from "./planner.js";

function lessonRow(l, owner) {
  const open = l.status === "live" || l.status === "scheduled";
  const seat = l.my_booking === "held";
  const status = { live: "Live now", scheduled: "Scheduled", ended: "Ended", cancelled: "Cancelled" }[l.status];
  const actions = h("div", { className: "actions" });
  const mover = () => {
    const at = h("input", { type: "datetime-local", "aria-label": "New start time" });
    return h("details", { className: "inline" }, h("summary", null, "Move"), h("div", { className: "actions" }, at,
      act("Move lesson", async () => { if (!at.value) throw new Error(t("Pick the new start time.")); await post(`/lessons/${l.id}/reschedule`, { starts_at: at.value }); }, "Lesson moved. Students were told.", "small")));
  };
  if (owner) {
    if (l.status === "scheduled") actions.append(
      act("Start lesson", async () => { await post(`/lessons/${l.id}/start`); location.hash = "#/class/" + l.id; }),
      act("Cancel lesson", () => post(`/lessons/${l.id}/cancel`), "Lesson cancelled and credits returned.", "plain"));
    if (l.status === "live") actions.append(h("a", { className: "button", href: "#/class/" + l.id }, "Enter classroom"));
    actions.append(h("a", { href: "#/register/" + l.id }, "Attendance"));
    if (open) actions.append(h("a", { href: "#/plan/" + l.id }, l.plan_status === "published" ? "Plan" : l.plan_status === "draft" ? "Plan (draft)" : "Write plan"), l.status === "scheduled" && mover());
  } else if (open) {
    if (seat && l.status === "live") actions.append(h("a", { className: "button", href: "#/class/" + l.id }, "Join class"));
    else if (seat) actions.append(h("span", { className: "tag" }, "Seat reserved"),
      act("Cancel seat", () => post(`/lessons/${l.id}/unbook`), "Seat cancelled and credits returned.", "plain"));
    else actions.append(act("Reserve seat", () => post(`/lessons/${l.id}/book`), "Seat reserved. You are charged only if you attend."));
  } else if (l.my_booking === "charged") actions.append(h("span", { className: "tag" }, "Attended"));
  if (!owner && l.plan_status === "published" && open) actions.append(h("a", { href: "#/plan/" + l.id }, "See plan"));
  if (open) actions.append(h("a", { href: `/api/lessons/${l.id}/calendar.ics` }, "Calendar"));
  if (l.recording_id) actions.append(h("a", { href: "#/watch/" + l.recording_id }, "Recording"));
  return [who(l.title, t("{when}, {min} min, {c} credits, {n} booked", { when: dateTime(l.starts_at), min: l.duration_min, c: credits(l.price_cents), n: l.booked }) + " ",
    h("span", { className: "tag" + (l.status === "live" ? " live" : "") }, status), l.objectives && h("div", { className: "goal", translate: false }, l.objectives.slice(0, 160))), actions];
}

export async function course(id) {
  const data = await api("/courses/" + id);
  const c = data.course;
  const page = h("div", null,
    h("h1", null, c.title),
    h("p", null, t("{subject} ({category}), {level}, in {language}. Taught by {teacher}. {c} credits a lesson, up to {seats} seats.", { subject: c.subject, category: t(c.category), level: t(c.level), language: c.language, teacher: c.teacher, c: credits(c.price_cents), seats: c.capacity })),
    h("p", null, c.description),
    h("details", null, h("summary", null, "Syllabus and teacher experience"),
      h("h3", null, "Syllabus"), h("p", { className: "pre" }, c.syllabus), h("h3", null, "Experience"), h("p", null, c.experience)),
    !data.owner && !data.enrolled && act("Join course (free)", () => post(`/courses/${id}/enroll`), "You joined the course."),
    !data.owner && h("p", { className: "hint" }, t("Reserving a seat holds the credits. They are charged only if you attend at least {pct}% of the lesson length while the teacher is present.", { pct: state.config.billable_percent })),
    h("h2", null, "Lessons"),
    rows(data.lessons, (l) => lessonRow(l, data.owner), "No lessons scheduled yet."));

  if (data.owner) page.append(h("details", { open: !data.lessons.some((l) => l.status === "scheduled") }, h("summary", null, "Plan and schedule the next lesson"), schedulerForm(c, data.lessons)));

  if (data.owner || data.enrolled) page.append(h("h2", null, "Tests, exams and assignments"),
    rows(data.assessments, (a) => [
      who(a.title, t("{kind}, open {from} to {to}, {min} min, weight {w}", { kind: t(a.kind[0].toUpperCase() + a.kind.slice(1)), from: dateTime(a.opens_at), to: dateTime(a.closes_at), min: a.duration_min, w: a.weight })),
      h("a", { className: "button plain", href: (data.owner ? "#/marking/" : "#/assessment/") + a.id },
        data.owner ? "Mark and release" : a.released ? "See result" : a.my_status === "in_progress" ? "Continue" : a.my_status ? "View submission" : "Open")],
      "Nothing set yet."));
  if (data.owner) {
    page.append(h("p", null, h("a", { className: "button", href: "#/new-assessment/" + id }, "Set a test, exam or assignment")), h("h2", null, "Gradebook"));
    const students = await api(`/courses/${id}/students`);
    page.append(students.length ? table(["Student", "Final grade", "Lessons attended"], students.map((s) =>
      [s.name, s.final == null ? "No results yet" : s.final + "%", t("{a} of {b}", { a: s.attendance.present, b: s.attendance.total })])) : h("p", { className: "empty" }, "No students yet."));
  } else if (data.gradebook?.results.length) {
    page.append(h("h2", null, "Your grades"), h("p", { className: "mark" }, t("Course grade: {g}%", { g: data.gradebook.final })),
      table(["Work", "Type", "Weight", "Score"], data.gradebook.results.map((r) => [r.title, r.kind, r.weight, r.missed ? "Missed" : r.percent + "%"])),
      data.gradebook.final >= (state.config.pass_percent ?? 50) && await claimButton(id));
  }
  return page;
}
