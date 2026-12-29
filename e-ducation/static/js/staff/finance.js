import { api, post } from "../api.js";
import { state } from "../state.js";
import { dateTime, credits, mzn } from "../state.js";
import { act, field, form, h, refresh, rows, toast, who } from "../ui.js";

export async function finance(me) {
  const d = await api("/staff/finance");
  const canAct = me.department === "management";
  const decide = (path, yes, no, done) => canAct ? h("div", { className: "actions" },
    act(yes, () => post(path, { decision: "approve" }), done), act(no, () => post(path, { decision: "reject" }), "Rejected.", "plain")) : h("span", { className: "hint" }, "Management decides");
  return h("div", null, h("h1", null, "Money desk"),
    !canAct && h("p", { className: "hint" }, "Read only. Management confirms and pays."),
    h("h2", null, "Payments to confirm"), h("p", { className: "hint" }, "Match each transaction ID with the M-Pesa or e-Mola statement before confirming. Payments marked review arrived with a different amount than requested."),
    rows(d.payments, (p) => [who(`${p.name}: ${p.purpose === "credits" ? credits(p.credits_cents) + " credits" : "subscription"}`,
      `${mzn(p.mzn_cents)}, ID ${p.reference}, ${p.email}, sent ${dateTime(p.created_at)}`, p.status === "review" && " (review)"), decide(`/staff/finance/payments/${p.id}`, "Confirm payment", "Reject", "Payment confirmed.")], "Nothing waiting."),
    h("h2", null, "Teacher payouts"), h("p", { className: "hint" }, "Send the money first, then mark it paid."),
    rows(d.payouts, (p) => [who(p.name, `${mzn(p.mzn_cents)} to ${p.destination}, asked ${dateTime(p.created_at)}`, p.needs_review && " (number is not the account's own)", p.status === "processing" && " (with the payment service)", p.failure && " " + p.failure),
      decide(`/staff/finance/payouts/${p.id}`, p.status === "processing" ? "Mark as paid" : d.method?.payouts ? "Send payout" : "Mark as paid", "Decline", "Payout recorded.")], "Nothing waiting."),
    h("h2", null, "Refund requests"),
    rows(d.refunds, (r) => {
      const note = h("input", { "aria-label": "Note for the decision", placeholder: "Note (optional)" });
      const send = (decision, done) => act(decision === "approve" ? "Approve refund" : "Reject", () => post(`/staff/finance/refunds/${r.id}`, { decision, note: note.value }), done, decision === "approve" ? "" : "plain");
      return [who(`${r.name}: ${credits(r.amount_cents)} credits for ${r.title}`, `${r.reason}. Asked by ${r.requested_by_name}.`),
        canAct ? h("div", { className: "actions" }, note, send("approve", "Refund approved."), send("reject", "Refund rejected.")) : h("span", { className: "hint" }, "Management decides")];
    }, "Nothing waiting."));
}
