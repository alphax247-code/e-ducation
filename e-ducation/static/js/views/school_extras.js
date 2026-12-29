/* School plan and fees, terms and report cards, guardians. Part of the school page. */
import { api, post } from "../api.js";
import { t } from "../i18n.js";
import { dateTime, mzn, state } from "../state.js";
import { act, field, form, h, refresh, rows, table, toast, who } from "../ui.js";

const LEAD = ["board", "director", "vice_director"];
const PLAN = { inactive: "No plan yet", active: "Active", grace: "Renew now: grace period", expired: "Expired: the school is read-only" };
const day = (e) => new Date(e * 1000).toLocaleDateString();

export async function planCard(d) {
  if (!["board", "director"].includes(d.me.role)) return null;
  const p = await api(`/schools/${d.school.id}/plan`), mode = state.config.payments_mode, id = d.school.id;
  const status = h("p", { className: "hint", role: "status" });
  const set = d.me.role === "board" && form([field("Students you expect this year", "predicted_students", { type: "number", min: 1, value: p.predicted, required: true,
    hint: "The fee follows the plan that holds this many students, or the real number if it is higher." })], "Save", async (v) => {
    await post(`/schools/${id}/plan`, { predicted_students: Number(v.predicted_students) }); toast("Saved."); refresh(); });
  const payForm = form([field("Months to pay", "months", { type: "number", min: 1, max: 12, value: 1, required: true }),
    mode === "manual" && field("Transaction ID", "reference", { required: true, minLength: 6 }),
    ["gateway", "mpesa"].includes(mode) && field("Phone number to charge", "msisdn", { type: "tel", value: state.me.phone || "", required: true, hint: "You get a request on this phone. Approve it with your PIN." })],
    p.next_tier ? t("Pay {a}", { a: mzn(p.next_tier.mzn_cents) + " / " + t("month") }) : "Pay", async (v) => {
      const r = await post(`/schools/${id}/plan/pay`, { ...v, months: Number(v.months) });
      if (r.status === "confirmed") { toast("Payment confirmed."); return refresh(); }
      status.textContent = t("Request sent. Approve it on your phone."); toast("Sent. The plan is extended once the payment is confirmed.");
    });
  return [h("h2", null, "School plan"),
    h("p", null, t(PLAN[p.state]), p.paid_until ? " · " + t("paid until {d}", { d: day(p.paid_until) }) : "", " · ", t("{n} of {c} students", { n: p.students, c: p.cap })),
    p.state === "grace" || p.state === "expired" ? h("p", { className: "hint" }, t("After the grace period of {n} days the school can be read but not changed until it is renewed.", { n: p.grace_days })) : null,
    table(["Plan", "Up to students", "Per month"], p.tiers.map((x) => [x.name + (p.next_tier && x.id === p.next_tier.id ? " ←" : ""), x.max, mzn(x.mzn_cents)])),
    p.next_tier ? null : h("p", { className: "hint" }, "Your school is larger than the biggest plan. Contact the e-Ducation team for a quote."),
    set, p.next_tier && payForm, status];
}

export async function termsSection(d) {
  if (!LEAD.includes(d.me.role)) return null;
  const id = d.school.id, terms = await api(`/schools/${id}/terms`), open = terms.find((x) => x.status === "open");
  const add = !open && form([field("Term name", "name", { required: true, hint: "For example Term 1 2027." }), field("Starts", "starts", { type: "date", required: true }), field("Ends", "ends", { type: "date", required: true })],
    "Open term", async (v) => { await post(`/schools/${id}/terms`, { name: v.name, starts_at: Math.floor(new Date(v.starts) / 1000), ends_at: Math.floor(new Date(v.ends) / 1000) }); toast("Term opened."); refresh(); });
  const closed = terms.filter((x) => x.status === "closed");
  const roll = closed.length > 0 && d.classes.length > 1 && form([field("Closed term", "term_id", { options: closed.map((x) => [x.id, x.name]) }),
    field("Move class", "from_class_id", { options: d.classes.map((c) => [c.id, c.name]) }), field("up to", "to_class_id", { options: d.classes.map((c) => [c.id, c.name]) }),
    h("label", { className: "check" }, h("input", { type: "checkbox", name: "everyone", value: "yes" }), "Move everyone, not only those who passed")],
    "Move class up", async (v) => {
      const r = await post(`/schools/${id}/rollover`, { term_id: Number(v.term_id), from_class_id: Number(v.from_class_id), to_class_id: Number(v.to_class_id), everyone: v.everyone === "yes" });
      toast(t("{a} moved up, {b} stay.", { a: r.moved.length, b: r.kept.length })); refresh(); });
  return [h("h2", null, "Terms and report cards"),
    h("p", { className: "hint" }, "Closing a term freezes every student's results. They become the report card and the transcript."),
    rows(terms, (x) => [who(x.name, `${day(x.starts_at)} – ${day(x.ends_at)} · `, t(x.status === "open" ? "Open" : "Closed")),
      x.status === "open" ? act("Close term", () => post(`/schools/${id}/terms/${x.id}/close`), "Term closed. Results are frozen.", "plain") : null], "No terms yet."),
    add, roll];
}

export function reportLinks(d, students) {
  if (!students.length) return null;
  const marks = LEAD.includes(d.me.role);
  return [h("h2", null, "Student reports"), rows(students, (s) => [who(s.name),
    h("div", { className: "actions" }, marks && h("a", { className: "button small ghost", href: `#/report/${d.school.id}/${s.id}` }, "Report card"),
      marks && h("a", { className: "button small ghost", href: `#/transcript/${d.school.id}/${s.id}` }, "Transcript"),
      guardianForm(d, s)), ], "")];
}

function guardianForm(d, s) {
  const f = form([field("Guardian's email", "email", { type: "email", required: true })], "Invite guardian",
    async (v) => { await post(`/schools/${d.school.id}/members/${s.id}/guardians`, { email: v.email, relation: "" }); toast("Invitation sent. The guardian must accept it."); f.reset(); });
  return f;
}

/* ---- report card and transcript pages (print-friendly) ---- */
const num = (x) => (x == null ? "–" : x);

export async function report(sid, mid) {
  const q = new URLSearchParams(location.hash.split("?")[1] || "").get("term");
  const terms = await api(`/schools/${sid}/terms`).catch(() => []);
  const term = q || (terms.find((x) => x.status === "closed") || terms[0] || {}).id;
  const r = await api(`/schools/${sid}/students/${mid}/report` + (term ? `?term=${term}` : ""));
  return h("div", { className: "report" }, h("h1", { translate: false }, r.student), h("p", { translate: false }, r.school + (r.class_name ? " · " + r.class_name : "") + (r.term ? " · " + r.term : "")),
    !r.closed && h("p", { className: "hint" }, "This term is still open. The marks are live and will be frozen when it closes."),
    table(["Subject", "Final mark", "Attendance"], r.rows.map((x) => [x.subject, num(x.final), x.attendance == null ? "–" : x.attendance + "%"])),
    h("p", null, h("strong", null, t("Average")), ": ", num(r.average), " · ", t("Attendance"), ": ", r.attendance == null ? "–" : r.attendance + "%", " · ", t(r.passed ? "Passing" : "Not yet passing")),
    r.remarks.length > 0 && [h("h2", null, "Remarks"), rows(r.remarks, (x) => who(x.author, x.note), "")],
    r.can_remark && form([field("Add a remark", "note", { type: "textarea", required: true, minLength: 3, maxLength: 500 })], "Save remark",
      async (v) => { await post(`/schools/${sid}/members/${mid}/remark`, { term_id: r.term_id, note: v.note }); toast("Saved."); refresh(); }),
    h("p", { className: "noprint" }, h("button", { type: "button", onclick: () => print() }, "Print"), " ", h("a", { href: "#/school/" + sid }, "Back to the school")),
    terms.length > 0 && h("p", { className: "noprint" }, terms.map((x) => h("a", { href: `#/report/${sid}/${mid}?term=${x.id}`, style: "margin-right:1rem" }, x.name))));
}

export async function transcript(sid, mid) {
  const r = await api(`/schools/${sid}/students/${mid}/transcript`);
  return h("div", { className: "report" }, h("h1", { translate: false }, r.student), h("p", { translate: false }, r.school),
    r.terms.length ? r.terms.map((x) => [h("h2", { translate: false }, x.term), table(["Subject", "Final mark", "Attendance"], x.rows.map((y) => [y.subject, num(y.final), y.attendance == null ? "–" : y.attendance + "%"])),
      h("p", null, t("Average"), ": ", num(x.average))]) : h("p", { className: "empty" }, "No closed terms yet."),
    h("p", { className: "noprint" }, h("button", { type: "button", onclick: () => print() }, "Print"), " ", h("a", { href: "#/school/" + sid }, "Back to the school")));
}

export { dateTime };
