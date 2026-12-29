import { t } from "../i18n.js";
/* A student's view of one test, exam or assignment. */
import { api, post } from "../api.js";
import { createOutbox } from "../net/outbox.js";
import { dateTime } from "../state.js";
import { act, check, field, form, h, refresh, toast } from "../ui.js";

function control(aid, q, number, outbox) {
  const url = `/assessments/${aid}/answers/${q.id}`;
  const save = (value) => outbox.put(url, { value });
  const box = h("div", { className: "sheet" }, h("h3", null, t("Question {n} ({p} points)", { n: number, p: q.points })), h("p", null, q.prompt));
  if (q.type === "choice" || q.type === "truefalse") {
    box.append(...q.options.map((o) => h("label", { className: "check" },
      h("input", { type: "radio", name: "q" + q.id, checked: q.value === o, onchange: () => save(o) }), o)));
  } else if (q.type === "file") {
    box.append(q.filename && h("p", null, "Uploaded: " + q.filename) || "", form([
      field("Your file", "file", { type: "file", required: true }),
      check("This is my own original work, and I agree it joins the school library under my name after results are released.", "consent"),
    ], "Upload work", async (_, el) => { await api(url, { form: new FormData(el) }); toast("Work uploaded."); refresh(); }));
  } else {
    let timer;
    const input = h(q.type === "essay" ? "textarea" : "input", { "aria-label": "Answer to question " + number, value: q.value });
    input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => save(input.value), 800); });
    input.addEventListener("change", () => { clearTimeout(timer); save(input.value); });
    box.append(input);
    box.flush = () => { clearTimeout(timer); save(input.value); };
  }
  return box;
}

export async function assessment(id) {
  const data = await api("/assessments/" + id);
  const a = data.assessment;
  const page = h("div", null, h("h1", null, a.title), h("p", null, t("{course}. Closes {when}. Time limit {n} minutes.", { course: data.course, when: dateTime(a.closes_at), n: a.duration_min })),
    a.instructions && h("p", null, a.instructions));

  if (!data.attempt) {
    const open = data.now >= a.opens_at && data.now < a.closes_at && !a.released;
    page.append(open ? act("Start now", () => post(`/assessments/${id}/begin`), "The clock is running.")
      : h("p", { className: "empty" }, data.now < a.opens_at ? "Opens " + dateTime(a.opens_at) + "." : "This has closed."));
  } else if (data.attempt.status === "in_progress") {
    const timer = h("div", { className: "timer", role: "timer" });
    const skew = data.now - Date.now() / 1000;
    const saved = h("p", { className: "hint", role: "status" }, "Answers save as you go.");
    const outbox = createOutbox((text) => { saved.textContent = text; });
    const boxes = data.questions.map((q, i) => control(id, q, i + 1, outbox));
    const tick = () => {
      const left = Math.max(0, Math.floor(data.attempt.deadline - (Date.now() / 1000 + skew)));
      timer.textContent = t("Time left {t}", { t: Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0") });
      if (!left) { clearInterval(handle); setTimeout(refresh, 12000); }
    };
    const handle = setInterval(tick, 1000);
    tick();
    page.cleanup = () => { clearInterval(handle); outbox.flush().catch(() => {}); };
    page.append(timer, saved, ...boxes, act("Submit for marking", async () => {
      boxes.forEach((b) => b.flush?.());
      await outbox.flush();
      await post(`/assessments/${id}/submit`);
    }, "Submitted."));
  } else {
    page.append(h("p", { className: "mark" }, data.score ? t("Result: {got} of {total} points", { got: data.score.got, total: data.score.total }) : "Submitted. Your result appears when the teacher releases it."),
      ...data.questions.map((q, i) => h("div", { className: "sheet" }, h("h3", null, t("Question {n}", { n: i + 1 })), h("p", null, q.prompt),
        h("p", null, "Your answer: " + (q.filename || q.value || "(none)")),
        data.score && h("p", { className: "mark" }, t("{got} of {total}.", { got: q.got ?? 0, total: q.points }) + " " + q.feedback))));
  }
  page.append(h("p", null, h("a", { href: "#/course/" + a.course_id }, "Back to the course")));
  return page;
}
