import { t as tr } from "../i18n.js";
/* Teacher side: write an assessment, mark submissions, release results. */
import { api, post } from "../api.js";
import { act, button, field, form, h, refresh, toast } from "../ui.js";

function questionEditor(number, remove) {
  const type = field("Question type", "type", { options: [["choice", "Multiple choice"], ["truefalse", "True or false"], ["short", "Short answer (auto-marked)"], ["essay", "Essay (you mark it)"], ["file", "File upload (you mark it)"]] });
  const options = field("Options, one per line", "options", { type: "textarea" });
  const answer = field("Correct answer", "answer", { hint: "For multiple choice, copy the correct option. Separate several accepted short answers with |" });
  const truth = field("Correct answer", "truth", { options: ["True", "False"] });
  const box = h("fieldset", { className: "sheet" }, h("legend", null, "Question " + number), type,
    field("Question", "prompt", { type: "textarea", required: true }), options, answer, truth,
    field("Points", "points", { type: "number", min: 1, value: 5, required: true }), button("Remove question", () => remove(box), "plain"));
  const get = (name) => box.querySelector(`[name=${name}]`).value;
  const sync = () => {
    const t = get("type");
    options.hidden = t !== "choice";
    answer.hidden = !["choice", "short"].includes(t);
    truth.hidden = t !== "truefalse";
  };
  type.addEventListener("change", sync);
  sync();
  box.value = () => ({ type: get("type"), prompt: get("prompt"), points: get("points"),
    options: get("options").split("\n").map((s) => s.trim()).filter(Boolean),
    answer: get("type") === "truefalse" ? get("truth") : get("answer").trim() });
  return box;
}

export function newAssessment(courseId) {
  const list = h("div", null);
  const add = () => list.append(questionEditor(list.children.length + 1, (b) => b.remove()));
  add();
  return h("div", null, h("h1", null, "Set a test, exam or assignment"), form([
    field("Type", "kind", { options: [["test", "Test"], ["exam", "Exam"], ["assignment", "Assignment"]] }),
    field("Title", "title", { required: true }),
    field("Instructions", "instructions", { type: "textarea" }),
    field("Opens", "opens_at", { type: "datetime-local", required: true }),
    field("Closes", "closes_at", { type: "datetime-local", required: true }),
    field("Time limit in minutes", "duration_min", { type: "number", min: 1, value: 30, required: true }),
    field("Weight in the course grade", "weight", { type: "number", min: 1, max: 100, value: 10, required: true }),
    list, button("Add question", add, "plain"), h("br"),
  ], "Save and publish", async (_, el) => {
    const top = (name) => el.querySelector(`:scope > div > [name=${name}]`).value;
    const data = Object.fromEntries(["kind", "title", "instructions", "opens_at", "closes_at", "duration_min", "weight"].map((n) => [n, top(n)]));
    await post(`/courses/${courseId}/assessments`, { ...data, questions: [...list.children].map((c) => c.value()) });
    toast("Published to your students.");
    location.hash = "#/course/" + courseId;
  }));
}

export async function marking(id) {
  const data = await api(`/assessments/${id}/attempts`);
  const a = data.assessment;
  return h("div", null, h("h1", null, "Marking: " + a.title),
    a.released ? h("p", { className: "mark" }, "Results are released.") : act("Release results", () => post(`/assessments/${id}/release`), "Results released. Uploaded work is now in the library."),
    !data.attempts.length && h("p", { className: "empty" }, "No submissions yet."),
    data.attempts.map((t) => h("details", { className: "sheet" },
      h("summary", null, `${t.name}: ${t.status === "graded" ? tr("marked, {got} of {total}", { got: t.score.got, total: t.score.total }) : t.status === "submitted" ? tr("needs marking") : tr("still working")}`),
      t.questions.map((q, i) => h("div", null, h("h3", null, tr("Question {n}", { n: i + 1 })), h("p", null, q.prompt),
        q.filename ? h("p", null, h("a", { href: `/api/attempts/${t.id}/files/${q.id}` }, "Download " + q.filename)) : h("p", null, "Answer: " + (q.value || "(none)")),
        form([field(tr("Points (out of {p})", { p: q.points }), "points", { type: "number", min: 0, max: q.points, step: "0.5", value: q.got, required: true }),
          field("Feedback", "feedback", { value: q.feedback })], "Save mark",
          async (values) => { await post(`/attempts/${t.id}/grade`, { ...values, question_id: q.id }); toast("Mark saved."); refresh(); })))),
    ), h("p", null, h("a", { href: "#/course/" + a.course_id }, "Back to the course")));
}
