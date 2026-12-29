/* Lesson plans and the scheduler. Students see a plan only after the teacher publishes it. */
import { api, post } from "../api.js";
import { t } from "../i18n.js";
import { dateTime, credits } from "../state.js";
import { button, field, form, h, refresh, toast } from "../ui.js";

/* The plan fields as one reusable block: goals, timed agenda, preparation, materials, homework. */
export function planFields(initial = {}) {
  const steps = (initial.agenda || []).map((s) => ({ ...s }));
  const list = h("ol", { className: "agenda" });
  const total = h("p", { className: "hint" });
  const draw = () => {
    list.replaceChildren(...steps.map((s, i) => h("li", null,
      h("input", { value: s.topic, placeholder: "Step", "aria-label": t("Step") + " " + (i + 1), maxLength: 120, oninput: (e) => { s.topic = e.target.value; sum(); } }),
      h("input", { type: "number", min: 1, max: 240, value: s.minutes, "aria-label": t("Minutes for step") + " " + (i + 1), className: "mins", oninput: (e) => { s.minutes = Number(e.target.value); sum(); } }),
      h("button", { type: "button", className: "plain small", "aria-label": t("Remove step") + " " + (i + 1), onclick: () => { steps.splice(i, 1); draw(); } }, "✕"))));
    sum();
  };
  const sum = () => { total.textContent = steps.length ? t("{n} minutes planned.", { n: steps.reduce((a, s) => a + (Number(s.minutes) || 0), 0) }) : ""; };
  draw();
  const el = h("div", { className: "plan-fields" },
    field("What students will achieve", "objectives", { type: "textarea", value: initial.objectives || "", maxLength: 2000, hint: "Publishing needs at least 10 characters here." }),
    h("label", null, "Agenda"), list, total,
    button("Add a step", () => { if (steps.length < 12) { steps.push({ topic: "", minutes: 10 }); draw(); } }, "plain small"),
    field("What to prepare before class", "prepare", { type: "textarea", value: initial.prepare || "", maxLength: 2000 }),
    field("Materials to bring", "materials", { type: "textarea", value: initial.materials || "", maxLength: 2000 }),
    field("Homework", "homework", { type: "textarea", value: initial.homework || "", maxLength: 2000 }));
  const fill = (p) => { Object.assign(initial, p); steps.splice(0, steps.length, ...p.agenda.map((s) => ({ ...s }))); draw();
    for (const k of ["objectives", "prepare", "materials", "homework"]) el.querySelector(`[name=${k}]`).value = p[k] || ""; };
  const read = () => ({ ...Object.fromEntries(["objectives", "prepare", "materials", "homework"].map((k) => [k, el.querySelector(`[name=${k}]`).value])),
    agenda: steps.filter((s) => s.topic.trim()).map((s) => ({ topic: s.topic.trim(), minutes: Number(s.minutes) || 1 })) });
  return { el, read, fill };
}

/* Next lesson for a course: title, time, optional weekly repeat, and its plan, in one go. */
export function schedulerForm(course, lessons) {
  const fields = planFields();
  const copy = button("Start from the last lesson's plan", async () => {
    const last = lessons.find((l) => l.plan_status);
    if (!last) return toast("No earlier plan to copy yet.", true);
    const r = await api(`/lessons/${last.id}/plan`);
    if (r.plan) { fields.fill(r.plan); toast("Copied. Adjust it for the next lesson."); }
  }, "plain");
  const f = form([
    field("Lesson title", "title", { required: true, maxLength: 120 }),
    field("Starts", "starts_at", { type: "datetime-local", required: true }),
    field("Length in minutes", "duration_min", { type: "number", min: 10, max: 240, value: 45, required: true }),
    field("Credits", "price", { type: "number", min: "0.01", step: "0.01", value: course.price_cents / 100 }),
    field("Repeat", "repeat_weeks", { options: [["0", "Just this lesson"], ...[1, 2, 3, 4, 5, 7, 11].map((n) => [String(n), t("Every week, {n} more time(s)", { n })])],
      hint: "Repeated lessons are created together. If any of them would break the daily limit, none are created." }),
    h("h3", null, "Plan for this lesson"), copy, fields.el,
    h("label", { className: "check" }, h("input", { type: "checkbox", name: "publish", value: "yes", checked: true }), "Publish the plan now, so students are told what is coming"),
  ], "Schedule lesson", async (v) => {
    const r = await post(`/courses/${course.id}/schedule`, { ...v, ...fields.read(), publish: v.publish === "yes" });
    toast(r.ids.length > 1 ? t("{n} lessons scheduled.", { n: r.ids.length }) : t("Lesson scheduled."));
    refresh();
  });
  return f;
}

export async function plan(id) {
  const d = await api(`/lessons/${id}/plan`);
  const l = d.lesson;
  const head = [h("p", null, h("a", { href: "#/course/" + l.course_id }, d.course.title)), h("h1", { translate: false }, l.title),
    h("p", null, dateTime(l.starts_at) + ", " + t("{n} min", { n: l.duration_min }) + ", " + t("with {name}", { name: d.course.teacher })),
    h("p", null, h("a", { href: `/api/lessons/${id}/calendar.ics` }, "Add to my calendar"))];
  if (d.owner) {
    const fields = planFields(d.plan ? { ...d.plan } : {});
    const published = d.plan?.status === "published";
    const save = (publish) => async (v) => { await post(`/lessons/${id}/plan`, { ...fields.read(), publish }); toast(publish ? "Plan published. Students have been told." : "Draft saved."); refresh(); };
    return h("div", null, ...head,
      h("p", { className: "tag" + (published ? "" : " draft") }, published ? "Published: students can see it" : "Draft: only you can see it"),
      published && h("p", { className: "hint" }, "Changes you save here are sent to students again."),
      form([fields.el], published ? "Save changes" : "Publish to students", save(true)),
      !published && h("p", null, button("Save as draft", async () => save(false)(), "plain")));
  }
  const p = d.plan;
  const block = (title, text) => text && h("section", null, h("h2", null, title), h("p", { className: "pre", translate: false }, text));
  return h("div", null, ...head, block("What you will achieve", p.objectives),
    p.agenda.length > 0 && h("section", null, h("h2", null, "Agenda"), h("ol", { className: "agenda-read" }, p.agenda.map((s) => h("li", null, h("span", { translate: false }, s.topic), h("small", null, t("{n} min", { n: s.minutes }))))))
    , block("Prepare before class", p.prepare), block("Bring", p.materials), block("Homework", p.homework),
    p.library.length > 0 && h("section", null, h("h2", null, "From the Library"), h("ul", null, p.library.map((x) => h("li", null, h("a", { href: "#/library", translate: false }, x.title + (x.author ? ", " + x.author : ""))))))
    , h("p", { className: "hint" }, t("Price: {c} credits.", { c: credits(l.price_cents) })));
}
