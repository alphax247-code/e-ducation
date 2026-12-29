/* Staff tools for the public side: live chat, announcements and forum moderation. */
import { api, post } from "../api.js";
import { LANGS } from "../i18n.js";
import { dateTime } from "../state.js";
import { act, button, field, form, h, refresh, rows, toast, who } from "../ui.js";
import { chip } from "./fmt.js";

const SYS = { "sys:queued": "Queued for an agent.", "sys:offline": "No agent was online when this started.", "sys:joined": "An agent joined.", "sys:closed": "Chat ended.", "sys:ticket": "Continued as a ticket.", "sys:idle": "Ended after a quiet spell." };
const canWrite = (me) => ["support", "management"].includes(me.department);

export async function chats(me) {
  const d = await api("/staff/chats");
  const page = h("div", null, h("h1", null, "Live chat"),
    h("p", { className: "hint" }, d.agents_online ? `${d.agents_online} support agent(s) online. Keep this page or an open chat on screen to count as online.` : "No support agent is online, so visitors are told to leave contact details."),
    rows(d.chats, (c) => [who(h("a", { href: "#/chatroom/" + c.id }, c.who), `${c.topic}, ${c.member ? "member" : "guest"}, started ${dateTime(c.created_at)}. ${c.agent ? "With " + c.agent : "Waiting"}.`, h("span", null, c.last_text || "")),
      c.status === "waiting" ? chip("amber", "Waiting") : chip("green", "Active")], "No open chats."));
  const timer = setInterval(() => document.hidden || refresh(), 6000);
  page.cleanup = () => clearInterval(timer);
  return page;
}

export async function chatroom(id, me) {
  let after = 0, closed = false;
  const first = await api(`/staff/chats/${id}`);
  const log = h("div", { className: "chat tall", role: "log", "aria-live": "polite" });
  const head = h("p", null);
  const seen = new Set();
  const paint = (v) => {
    for (const m of v.messages) {
      if (seen.has(m.id)) continue;
      seen.add(m.id); after = Math.max(after, m.id);
      log.append(h("p", { className: "line " + m.sender }, m.sender === "staff" && h("small", null, (m.staff_name || "Staff") + ": "), m.sender === "system" ? SYS[m.body] || m.body : m.body));
      log.scrollTop = log.scrollHeight;
    }
    closed = v.status === "closed";
    head.replaceChildren(h("strong", null, v.user ? `${v.user.name} (${v.user.email}, ${v.user.phone || "no phone"})` : `${v.guest_name} (guest, ${v.guest_contact})`),
      ` · ${v.topic} · ${v.status}`, v.agent ? ` · with ${v.agent}` : "", v.user && [" · ", h("a", { href: "#/user/" + v.user.id }, "account")]);
  };
  paint(first);
  const input = h("input", { "aria-label": "Message", placeholder: "Write to the user", maxLength: 2000 });
  const send = async (e) => {
    e.preventDefault();
    if (!input.value.trim()) return;
    try { await post(`/staff/chats/${id}/send`, { body: input.value, nonce: crypto.randomUUID().slice(0, 18) }); input.value = ""; poll(); } catch (err) { toast(err.message, true); }
  };
  const poll = async () => { try { paint(await api(`/staff/chats/${id}?after=${after}`)); } catch { /* try again next tick */ } };
  const timers = [setInterval(poll, 3000), setInterval(() => api("/staff/chats").catch(() => {}), 30000)];
  const page = h("div", null, h("p", null, h("a", { href: "#/chat" }, "All chats")), h("h1", null, "Chat"), head, log,
    canWrite(me) && h("form", { className: "send", onsubmit: send }, input, h("button", { type: "submit" }, "Send")),
    canWrite(me) && h("div", { className: "actions" },
      first.assigned_to == null || first.status === "waiting" ? button("Take this chat", async () => { await post(`/staff/chats/${id}/claim`); refresh(); }) : null,
      button("End chat", async () => { await post(`/staff/chats/${id}/close`); poll(); }, "plain"),
      first.user_id ? button("Continue as ticket", async () => { const r = await post(`/staff/chats/${id}/ticket`); location.hash = "#/ticket/" + r.ticket_id; }, "plain") : h("small", null, "Guests cannot get tickets; reply here or by their contact details.")));
  page.cleanup = () => timers.forEach(clearInterval);
  return page;
}

export async function announcements(me) {
  const list = await api("/staff/announcements");
  return h("div", null, h("h1", null, "Announcements"), h("p", { className: "hint" }, "Shown on the public landing page. Pick a language to show it only to people reading in that language."),
    canWrite(me) && h("details", { open: !list.length }, h("summary", null, "New announcement"),
      form([field("Title", "title", { required: true, minLength: 4, maxLength: 140 }), field("Message", "body", { type: "textarea", required: true, minLength: 10, maxLength: 3000 }),
        field("Language", "language", { options: [["all", "Everyone"], ...Object.entries(LANGS)] }),
        h("label", { className: "check" }, h("input", { type: "checkbox", name: "pinned", value: "yes" }), "Pin to the top")], "Publish",
        async (v) => { await post("/staff/announcements", { ...v, pinned: v.pinned === "yes" }); toast("Published."); refresh(); })),
    rows(list, (a) => [who(a.title, `${a.language}, by ${a.author}, ${dateTime(a.created_at)}${a.pinned ? ", pinned" : ""}`, h("span", { className: "pre" }, a.body)),
      canWrite(me) && act(a.published ? "Unpublish" : "Publish again", () => post("/staff/announcements/" + a.id, { title: a.title, body: a.body, language: a.language, pinned: !!a.pinned, published: !a.published }), "Updated.", "plain")], "Nothing announced yet."));
}

export async function moderation(me) {
  const list = await api("/staff/forum/reports");
  return h("div", null, h("h1", null, "Forum reports"), h("p", { className: "hint" }, "Hiding a post replaces it with a notice. Everything is recorded in the audit trail."),
    rows(list, (r) => [who(h("a", { href: "/#/forum/" + r.thread_id, target: "_blank", rel: "noopener" }, `Post by ${r.author}`), `${r.report_count} report(s). Latest: "${r.reason}" from ${r.reporter}.`, h("span", { className: "pre" }, r.excerpt)),
      canWrite(me) && h("div", { className: "actions" }, act("Hide post", () => post(`/staff/forum/posts/${r.post_id}/hide`, { note: r.reason }), "Hidden.", ""),
        act("Dismiss report", () => post(`/staff/forum/reports/${r.id}/dismiss`), "Dismissed.", "plain"),
        act("Close discussion", () => post(`/staff/forum/threads/${r.thread_id}/flags`, { locked: true }), "Discussion closed.", "plain"))], "No open reports."));
}
