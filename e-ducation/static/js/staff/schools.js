import { api, post } from "../api.js";
import { credits, dateTime, mzn } from "../state.js";
import { act, h, rows, who } from "../ui.js";

export async function schoolsDesk(me) {
  const d = await api("/staff/schools");
  const can = ["support", "management"].includes(me.department), money = me.department === "management";
  const note = () => h("input", { "aria-label": "Note for the decision", placeholder: "Note (required to reject or suspend)" });
  return h("div", null, h("h1", null, "Schools"),
    h("p", { className: "hint" }, "Certify a school only after checking its registration number with the authority it names. Suspending pauses its classes, library and payouts."),
    rows(d.schools, (s) => { const n = note(); const go = (decision, label, cls) => act(label, () => post(`/staff/schools/${s.id}`, { decision, note: n.value }), "Decision saved.", cls);
      return [who(`${s.name} (${s.status})`, `${s.kind || "School"}, ${s.country}. Registration ${s.registration_no}, certified by ${s.authority}.`,
        h("span", null, ` Contact ${s.contact_email}, ${s.contact_phone}. Applicant ${s.applicant} (${s.applicant_email}). ${s.people} people. School credits ${credits(s.balance)}. Plan ${s.plan_tier || "none"} for ${s.students} students, expected ${s.predicted_students}, ${s.paid_until ? "paid until " + new Date(s.paid_until * 1000).toLocaleDateString() : "no payment yet"}.`), s.notes && ` ${s.notes}`),
        can ? h("div", { className: "actions" }, n, s.status !== "certified" && go("certify", "Certify"), s.status === "pending" && go("reject", "Reject", "plain"),
          s.status === "certified" && go("suspend", "Suspend", "plain"),
          money && s.status === "certified" && act("Add 30 days", () => post(`/staff/schools/${s.id}/plan`, { days: 30, note: n.value }), "Plan extended. This is recorded in the audit log.", "plain")) : null]; }, "No schools yet."),
    h("h2", null, "School payouts"), h("p", { className: "hint" }, "Send the money first, then mark it paid."),
    rows(d.payouts, (p) => [who(p.name, `${mzn(p.mzn_cents)} to ${p.destination}, asked ${dateTime(p.created_at)}`),
      money ? h("div", { className: "actions" }, act("Mark as paid", () => post(`/staff/schools/payouts/${p.id}`, { decision: "paid" }), "Payout recorded."),
        act("Decline", () => post(`/staff/schools/payouts/${p.id}`, { decision: "rejected" }), "Returned to the school.", "plain")) : h("span", { className: "hint" }, "Management decides")], "Nothing waiting."));
}
