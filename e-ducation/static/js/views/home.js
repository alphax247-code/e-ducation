import { api } from "../api.js";
import { state, clock, day, dateTime, credits } from "../state.js";
import { t } from "../i18n.js";
import { h, rows, who } from "../ui.js";

export async function home() {
  const [timetable, mine, next] = await Promise.all([api("/timetable"), api("/my/courses"), api("/next")]);
  const limit = state.me.daily_limit;
  const slots = Array.from({ length: limit }, (_, i) => {
    const c = timetable.classes[i];
    if (!c) return h("li", { className: "free" }, "Free period");
    return h("li", { className: "taken" }, h("a", { href: "#/course/" + c.course_id }, h("time", null, clock(c.starts_at)),
      h("strong", null, c.title), h("div", null, c.teacher_id === state.me.id ? "You teach" : c.teacher),
      c.status === "live" && h("span", { className: "tag live" }, "Live now")));
  });
  const courseRow = (c) => [who(h("a", { href: "#/course/" + c.id }, c.title), t("{subject} with {teacher}", { subject: c.subject, teacher: c.teacher })),
    h("span", null, t("{c} credits a lesson", { c: credits(c.price_cents) }))];
  return h("div", null,
    h("div", { className: "board" }, h("h1", null, day(timetable.day)),
      h("p", null, t("{n} of {max} classes today, teaching and learning together.", { n: timetable.classes.length, max: limit })),
      h("ol", { className: "periods" }, slots)),
    nextBlock(next),
    h("h2", null, "Coming up"),
    rows(timetable.upcoming, (l) => [who(h("a", { href: "#/course/" + l.course_id }, l.title), t("{subject} with {teacher}", { subject: l.course, teacher: l.teacher })),
      h("span", null, dateTime(l.starts_at))], "Nothing booked after today. Find a course to reserve a seat."),
    h("h2", null, "Courses you study"),
    rows(mine.learning, courseRow, h("span", null, "You have not joined a course yet. ", h("a", { href: "#/courses" }, "Browse courses"))),
    h("h2", null, "Courses you teach"),
    rows(mine.teaching, courseRow, h("span", null, "Share something you know. ", h("a", { href: "#/teach" }, "Create a course"))));
}

/* What each person should look at next: lessons with their plans, and gaps a teacher should fill. */
function nextBlock(n) {
  const learn = n.learning.slice(0, 3), teach = n.teaching.filter((l) => l.plan_status !== "published").slice(0, 3);
  if (!learn.length && !teach.length && !n.unscheduled_courses.length) return null;
  return h("section", { className: "next" }, h("h2", null, "What comes next"),
    learn.length > 0 && rows(learn, (l) => [who(h("a", { href: l.plan_status === "published" ? "#/plan/" + l.id : "#/course/" + l.course_id, translate: false }, l.title),
      t("{subject} with {teacher}", { subject: l.course, teacher: l.teacher }), h("span", { translate: false, className: "goal" }, l.objectives || ""),
      !l.objectives && h("small", null, "The teacher has not shared a plan yet.")), h("span", null, dateTime(l.starts_at))]),
    teach.length > 0 && rows(teach, (l) => [who(h("a", { href: "#/plan/" + l.id, translate: false }, l.title), "Plan not published: students cannot see what to expect."),
      h("span", null, dateTime(l.starts_at))]),
    n.unscheduled_courses.map((c) => h("p", { className: "nudge" }, h("span", { translate: false }, c.title), ": ", t("no lesson is scheduled."), " ", h("a", { href: "#/course/" + c.id }, "Plan and schedule the next lesson"))));
}
