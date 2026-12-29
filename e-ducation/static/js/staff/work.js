/* The loop between Board and departments: directives down, weekly reports up. */
import { api, post } from "../api.js";
import { dateTime } from "../state.js";
import { act, field, form, h, refresh, rows, toast, who } from "../ui.js";
import { chip } from "./fmt.js";

const DEPT = { management: "Management", tech: "Tech", support: "Customer service" };

export async function directives(me) {
  const list = await api("/staff/directives");
  return h("div", null, h("h1", null, "Board directives"),
    me.department === "board" && h("details", null, h("summary", null, "Give a department a directive"), form([
      field("Department", "department", { options: Object.entries(DEPT) }), field("Title", "title", { required: true }),
      field("What the Board needs", "body", { type: "textarea", required: true }), field("Respond by", "due_at", { type: "datetime-local", required: true }),
      field("Priority", "priority", { options: [["normal", "Normal"], ["high", "High"]] })], "Send directive", async (d) => { await post("/staff/directives", d); toast("Directive sent."); refresh(); })),
    rows(list, (d) => {
      const reply = h("input", { "aria-label": "Reply", placeholder: "Reply to the Board" });
      const mine = me.department === "board" || me.department === d.department;
      return [who(`${d.title} (${DEPT[d.department]})`, d.body, `Due ${dateTime(d.due_at)}. From ${d.issued_by_name}.`,
        ...d.replies.map((r) => h("div", { className: "hint" }, `${dateTime(r.created_at)}, ${r.name}: ${r.body}`))),
        h("div", { className: "actions" }, d.status === "closed" ? chip("green", "Closed") : d.overdue ? chip("red", "Overdue") : chip("amber", d.priority === "high" ? "High priority" : "Open"),
          mine && d.status === "open" && [reply, act("Reply", () => post(`/staff/directives/${d.id}/reply`, { body: reply.value }), "Reply sent.", "plain")],
          me.department === "board" && d.status === "open" && act("Close", () => post(`/staff/directives/${d.id}/close`), "Closed.", "plain"))];
    }, "No directives yet."));
}

export async function reports(me) {
  const { reports: list, week } = await api("/staff/reports");
  const writer = me.department !== "board";
  const mineNow = list.find((r) => r.department === me.department && r.week === week);
  return h("div", null, h("h1", null, "Weekly status reports"), h("p", { className: "hint" }, `Each department reports to the Board once a week. This is week ${week}.`),
    writer && h("details", { open: !mineNow }, h("summary", null, mineNow ? "Update this week's report" : "Send this week's report"), form([
      field("How is the department doing?", "status", { options: [["green", "On track"], ["amber", "Watch: some risk"], ["red", "Problem: the Board should know"]], value: mineNow?.status }),
      field("Summary of the week", "summary", { type: "textarea", required: true, minLength: 20, value: mineNow?.summary }),
      field("Risks", "risks", { type: "textarea", value: mineNow?.risks, hint: "Required when the status is not on track." }),
      field("Next steps", "next_steps", { type: "textarea", value: mineNow?.next_steps })], "Send to the Board", async (d) => { await post("/staff/reports", d); toast("Report sent to the Board."); refresh(); })),
    rows(list, (r) => [who(`${DEPT[r.department] || r.department}, ${r.week}`, r.summary, r.risks && "Risks: " + r.risks, r.next_steps && "Next: " + r.next_steps, `By ${r.author}, ${dateTime(r.created_at)}`),
      chip(r.status, { green: "On track", amber: "Watch", red: "Problem" }[r.status])], "No reports yet."));
}
