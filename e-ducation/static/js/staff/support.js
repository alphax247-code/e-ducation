import { api, post } from "../api.js";
import { credits, dateTime, mzn } from "../state.js";
import { act, button, field, form, h, refresh, rows, table, toast, who } from "../ui.js";
import { chip } from "./fmt.js";

let filter = "active", assigned = "";
const STATUS = { open: "Waiting for us", waiting_user: "Waiting for user", resolved: "Resolved" };

export async function queue(me) {
  const list = await api(`/staff/tickets?status=${filter}&assigned=${assigned}`);
  const pick = (label, value, current, set) => h("button", { type: "button", "aria-pressed": String(current === value), onclick: () => { set(value); refresh(); } }, label);
  return h("div", null, h("h1", null, "Help tickets"),
    h("div", { className: "tabs" }, pick("Active", "active", filter, (v) => (filter = v)), pick("Waiting for us", "open", filter, (v) => (filter = v)),
      pick("Waiting for user", "waiting_user", filter, (v) => (filter = v)), pick("Resolved", "resolved", filter, (v) => (filter = v)), h("span", null, " "),
      pick("Everyone's", "", assigned, (v) => (assigned = v)), pick("Mine", "me", assigned, (v) => (assigned = v)), pick("Unassigned", "none", assigned, (v) => (assigned = v))),
    rows(list, (t) => [who(h("a", { href: "#/ticket/" + t.id }, t.subject), `${t.user_name}, ${t.category}. Opened ${dateTime(t.created_at)}. ${t.assignee ? "With " + t.assignee : "Unassigned"}.`),
      h("div", { className: "pill-row" }, t.overdue ? chip("red", "Past first-reply target") : null, t.priority !== "normal" ? chip("amber", t.priority) : null, h("span", { className: "tag" }, STATUS[t.status]))], "No tickets here."));
}

export async function ticket(id, me) {
  const d = await api("/staff/tickets/" + id);
  const t = d.ticket;
  const canAct = ["support", "management"].includes(me.department);
  const body = h("textarea", { "aria-label": "Message", placeholder: "Write a reply the user will see" });
  const send = (internal) => button(internal ? "Save private note" : "Send reply", async () => {
    if (!body.value.trim()) return toast("Write a message first.", true);
    try { await post(`/staff/tickets/${id}/reply`, { body: body.value, internal }); toast(internal ? "Note saved." : "Reply sent."); refresh(); } catch (e) { toast(e.message, true); }
  }, internal ? "plain" : "");
  const set = (data, label, cls) => act(label, () => post(`/staff/tickets/${id}/update`, data), "Updated.", cls || "plain");
  const reason = h("input", { "aria-label": "Reason for the refund", placeholder: "Why is a refund fair?" });
  return h("div", null, h("p", null, h("a", { href: "#/" }, "Back to the queue")), h("h1", null, t.subject),
    h("p", null, `${t.user_name} (${t.user_email}), ${t.category}. ${STATUS[t.status]}. ${t.assignee ? "With " + t.assignee : "Unassigned"}. `, h("a", { href: "#/user/" + t.user_id }, "See this user's account")),
    h("div", { className: "thread" }, d.messages.map((m) => h("div", { className: "msg " + (m.internal ? "note" : m.from_staff ? "staff" : "") },
      h("small", null, (m.from_staff ? m.staff_name : t.user_name) + (m.internal ? " (private note)" : "") + ", " + dateTime(m.created_at)), m.body))),
    canAct && h("div", null, body, h("div", { className: "actions" }, send(false), send(true),
      set({ assign: "me" }, "Assign to me"), t.status !== "resolved" ? set({ status: "resolved" }, "Mark resolved", "") : set({ status: "open" }, "Reopen"),
      set({ priority: t.priority === "urgent" ? "normal" : "urgent" }, t.priority === "urgent" ? "Remove urgent" : "Mark urgent"))),
    canAct && [h("h2", null, "Refund a lesson"), h("p", { className: "hint" }, "Only lessons the user was charged for, within the refund window. Management approves."),
      rows(d.lessons.filter((l) => l.status === "charged"), (l) => [who(l.title, `${dateTime(l.starts_at)}, ${credits(l.price_cents)} credits`),
        h("div", { className: "actions" }, reason, button("Ask for refund", async () => {
          try { await post("/staff/refunds", { lesson_id: l.id, user_id: t.user_id, ticket_id: t.id, reason: reason.value }); toast("Refund sent to management."); refresh(); } catch (e) { toast(e.message, true); }
        }, "plain"))], "No charged lessons to refund.")]);
}

export async function users(id, me) {
  if (id) return userPage(id, me);
  const out = h("div", null);
  return h("div", null, h("h1", null, "Find a user"), form([field("Name or email", "q", { required: true, minLength: 2 })], "Search", async (d) => {
    const found = await api("/staff/users?q=" + encodeURIComponent(d.q));
    out.replaceChildren(rows(found, (u) => [who(h("a", { href: "#/user/" + u.id }, u.name), `${u.email}, joined ${dateTime(u.created_at)}`), u.suspended ? chip("red", "Suspended") : ""], "No one found."));
  }), out);
}

async function userPage(id, me) {
  const d = await api("/staff/users/" + id);
  const u = d.user, canAct = ["support", "management"].includes(me.department);
  const reason = h("input", { "aria-label": "Reason", placeholder: "Reason (kept in the audit trail)" });
  return h("div", null, h("p", null, h("a", { href: "#/users" }, "Back to search")), h("h1", null, u.name), h("p", null, `${u.email}. Joined ${dateTime(u.created_at)}. `, u.suspended ? chip("red", "Suspended") : chip("green", "Active"), u.teacher_until > Date.now() / 1000 ? " Teaching until " + dateTime(u.teacher_until) : ""),
    h("div", { className: "figures" }, h("div", null, h("strong", null, credits(d.wallet)), "credits to spend"), h("div", null, h("strong", null, credits(d.held)), "on hold"), h("div", null, h("strong", null, credits(d.earnings)), "earnings")),
    canAct && h("div", { className: "actions" }, reason, act(u.suspended ? "Restore account" : "Suspend account", () => post(`/staff/users/${id}/suspend`, { suspend: !u.suspended, reason: reason.value }), "Done.", u.suspended ? "" : "danger")),
    h("h2", null, "Lessons"), table(["Lesson", "Date", "Seat", "Minutes in class", "Credits"], d.bookings.map((b) => [b.title, dateTime(b.starts_at), b.status, Math.floor(b.seconds / 60), credits(b.price_cents)])),
    h("h2", null, "Payments"), table(["Date", "What", "Amount", "Status", "Transaction ID"], d.payments.map((p) => [dateTime(p.created_at), p.purpose, mzn(p.mzn_cents), p.status, p.reference])),
    h("h2", null, "Connection in recent classes"), d.connection.length ? table(["Lesson", "When", "Average level (0 sound, 4 full)", "Packet loss"], d.connection.map((c) => [c.lesson_id, dateTime(c.at), c.tier, c.loss + "%"])) : h("p", { className: "empty" }, "No measurements."),
    h("h2", null, "Tickets"), rows(d.tickets, (t) => [who(h("a", { href: "#/ticket/" + t.id }, t.subject), dateTime(t.created_at)), h("span", { className: "tag" }, STATUS[t.status])], "None."));
}

export async function libraryReports(me) {
  const list = await api("/staff/library-reports");
  const can = ["support", "management"].includes(me.department);
  return h("div", null, h("h1", null, "Library reports"), rows(list, (r) => [who(`${r.title} by ${r.author}`, `${r.reason} Reported by ${r.reporter}, ${dateTime(r.created_at)}.`),
    can ? h("div", { className: "actions" }, act("Remove work", () => post(`/staff/library-reports/${r.id}`, { decision: "remove" }), "Removed.", "danger"), act("Keep work", () => post(`/staff/library-reports/${r.id}`, { decision: "keep" }), "Kept.", "plain")) : ""], "No open reports."));
}
