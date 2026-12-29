/* Help centre: answers first, then a person (live chat), then a ticket for anything that needs follow-up. */
import { api, post, transient, wait } from "../api.js";
import { lang, t } from "../i18n.js";
import { dateTime, state } from "../state.js";
import { act, button, field, form, h, refresh, rows, toast, who } from "../ui.js";
import { faqs } from "./faq.js";

const STATUS = { open: "We are reading it", waiting_user: "Waiting for your reply", resolved: "Resolved" };
const TOPICS = [["account", "My account"], ["payments", "Payments and credits"], ["lessons", "A lesson"], ["technical", "Sound, picture or connection"], ["other", "Something else"]];
const SYSTEM = {
  "sys:queued": "You are in the queue. An agent will join shortly.",
  "sys:offline": "Nobody is online right now. Keep this page open, or we will use the contact details you gave to reply.",
  "sys:joined": "An agent joined the chat.", "sys:closed": "The chat has ended.",
  "sys:ticket": "We continued this as a support ticket. You will find it under Help after you sign in.", "sys:idle": "The chat ended because it was quiet for a while." };

function faqPanel() {
  const list = h("div", null);
  const draw = (term = "") => {
    const needle = term.trim().toLowerCase();
    const hits = faqs().filter((f) => !needle || (t(f.q) + " " + t(f.a)).toLowerCase().includes(needle));
    list.replaceChildren(...(hits.length ? hits.map((f) => h("details", null, h("summary", null, f.q), h("p", null, f.a))) : [h("p", { className: "empty" }, "No answer matches. Try another word, or ask us in the live chat.")]));
  };
  draw();
  const search = h("input", { type: "search", placeholder: "Search the questions", "aria-label": "Search the questions" });
  search.addEventListener("input", () => draw(search.value));
  return h("div", null, h("h2", null, "Questions people ask"), search, list);
}

function chatPanel() {
  const KEY = "edu_chat";
  const store = { get: () => { try { return sessionStorage.getItem(KEY); } catch { return null; } },
    set: (v) => { try { v ? sessionStorage.setItem(KEY, v) : sessionStorage.removeItem(KEY); } catch { /* private mode */ } } };
  const root = h("div", null);
  const state_ = { token: store.get(), after: 0, seen: new Set(), timer: 0, delay: 3000, dead: false };
  const stop = () => { state_.dead = true; clearTimeout(state_.timer); };

  const start = () => {
    const member = !!state.me;
    root.replaceChildren(h("h2", null, "Talk to a person"),
      h("p", null, state.config.staff_online ? "Support is online. Ask your question and an agent will join." : "Nobody is online right now. Leave your question and your contact, and we will reply."),
      form([!member && field("Your name", "name", { required: true, minLength: 2, maxLength: 80 }),
        !member && field("Email or phone", "contact", { required: true, minLength: 5, maxLength: 120, hint: "So we can answer if you leave the page." }),
        field("What is it about?", "topic", { options: TOPICS }),
        field("Your question", "message", { type: "textarea", required: true, minLength: 3, maxLength: 2000 })], "Start chat",
        async (d) => { const r = await post("/chat/start", { ...d, language: lang }); state_.token = r.token; store.set(r.token); open(); }));
  };

  const open = () => {
    const log = h("div", { className: "chat tall", role: "log", "aria-live": "polite" });
    const status = h("p", { className: "hint" });
    const input = h("input", { "aria-label": "Message", placeholder: "Type a message", maxLength: 2000, required: true, autocomplete: "off" });
    const sendForm = h("form", { className: "send" }, input, h("button", { type: "submit" }, "Send"));
    const after = h("div", null);
    let closed = false;
    const line = (m) => {
      if (state_.seen.has(m.id)) return;
      state_.seen.add(m.id);
      const text = m.sender === "system" ? t(SYSTEM[m.body] || m.body) : m.body;
      log.append(h("p", { className: "line " + m.sender }, m.sender === "staff" && h("small", null, (m.staff_name || t("Support")) + ": "), h("span", { translate: false }, text)));
      log.scrollTop = log.scrollHeight;
    };
    const poll = async () => {
      if (state_.dead) return;
      try {
        const v = await api(`/chat/${state_.token}?after=${state_.after}`);
        v.messages.forEach((m) => { line(m); state_.after = Math.max(state_.after, m.id); });
        status.textContent = v.status === "waiting" ? (v.queue_ahead ? t("Waiting. {n} chat(s) ahead of you.", { n: v.queue_ahead }) : t("Waiting for the next agent."))
          : v.status === "active" ? t("{name} is helping you.", { name: v.agent || t("Support") }) : t("This chat has ended.");
        if (v.status === "closed" && !closed) {
          closed = true; sendForm.hidden = true; close.hidden = true;
          after.replaceChildren(v.rating ? h("p", null, "Thank you for rating us.") : h("div", null, h("h3", null, "How did we do?"),
            h("div", { className: "actions" }, [1, 2, 3, 4, 5].map((n) => act(t("{n} star(s)", { n }), () => post(`/chat/${state_.token}/rate`, { rating: n }), "Thank you.", "plain")))),
            button("Start a new chat", () => { store.set(null); state_.token = null; state_.after = 0; state_.seen.clear(); stop(); state_.dead = false; start(); }, "plain"));
        }
        state_.delay = v.status === "closed" ? 0 : document.hidden ? 12000 : 3000;
      } catch (e) {
        if (e.status === 404) { store.set(null); return start(); }
        state_.delay = Math.min(state_.delay * 2, 15000);
      }
      if (state_.delay && !state_.dead) state_.timer = setTimeout(poll, state_.delay);
    };
    sendForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const body = input.value.trim();
      if (!body) return;
      const nonce = crypto.randomUUID().slice(0, 18);
      input.value = "";
      for (let tries = 0; tries < 4; tries++) {
        try { await post(`/chat/${state_.token}/send`, { body, nonce }); clearTimeout(state_.timer); poll(); return; }
        catch (err) { if (!transient(err) || tries === 3) { input.value = body; return toast(err.message, true); } await wait(1500 * (tries + 1)); }
      }
    });
    const close = button("End chat", () => post(`/chat/${state_.token}/close`).then(() => { clearTimeout(state_.timer); poll(); }), "plain small");
    root.replaceChildren(h("h2", null, "Live chat"), status, log, sendForm, close, after);
    poll();
  };
  state_.token ? open() : start();
  root.cleanup = stop;
  return root;
}

export async function help(id) {
  if (id) return thread(id);
  const mine = state.me ? await api("/help") : null;
  const panels = { faq: faqPanel(), chat: chatPanel(), ticket: ticketPanel(mine) };
  const tabs = h("div", { className: "tabs", role: "tablist" });
  const body = h("div", null);
  const show = (name) => {
    tabs.replaceChildren(...[["faq", "Answers"], ["chat", "Live chat"], ["ticket", "Send a ticket"]].map(([k, label]) =>
      h("button", { type: "button", role: "tab", className: "plain", "aria-selected": String(k === name), "aria-pressed": String(k === name), onclick: () => show(k) }, label)));
    body.replaceChildren(panels[name]);
  };
  show(new URLSearchParams(location.hash.split("?")[1] || "").get("tab") || "faq");
  const page = h("div", null, h("h1", null, "Help centre"), tabs, body);
  page.cleanup = () => panels.chat.cleanup?.();
  return page;
}

function ticketPanel(d) {
  if (!d) return h("div", null, h("h2", null, "Send a ticket"), h("p", null, h("a", { href: "#/signin" }, "Sign in"), " ", t("to send a ticket and follow the replies.")));
  return h("div", null, h("h2", null, "Send a ticket"), h("p", null, "Tell us what went wrong. A real person replies, usually within a few hours."),
    form([field("What is it about?", "category", { options: d.categories }),
      field("Lesson it is about (if any)", "lesson_id", { options: [["", "None"], ...d.lessons.map((l) => [l.id, `${l.title}, ${dateTime(l.starts_at)}`])] }),
      field("Short title", "subject", { required: true, minLength: 5, maxLength: 150 }),
      field("What happened?", "body", { type: "textarea", required: true, minLength: 10, hint: "Include what you expected, and any transaction ID if it is about a payment." })], "Send to support",
      async (data) => { const r = await post("/help", data); toast("Sent. We will reply here."); location.hash = "#/help/" + r.id; }),
    h("h2", null, "Your tickets"), rows(d.tickets, (x) => [who(h("a", { href: "#/help/" + x.id }, x.subject), t("{category}, updated {when}", { category: t(x.category), when: dateTime(x.updated_at) })), h("span", { className: "tag" }, STATUS[x.status])], "You have not asked for help yet."));
}

async function thread(id) {
  const d = await api("/help/" + id);
  const t = d.ticket;
  return h("div", null, h("p", null, h("a", { href: "#/help" }, "Back to help")), h("h1", null, t.subject), h("p", null, STATUS[t.status] + "."),
    h("div", { className: "thread" }, d.messages.map((m) => h("div", { className: "msg " + (m.from_staff ? "staff" : "") }, h("small", null, (m.from_staff ? "e-Ducation support" : "You") + ", " + dateTime(m.created_at)), m.body))),
    form([field("Reply", "body", { type: "textarea", required: true })], "Send reply", async (data) => { await post(`/help/${id}/reply`, data); refresh(); }),
    t.status === "resolved" && h("div", null, h("h2", null, t.rating ? "Thank you for rating us" : "How did we do?"),
      !t.rating && h("div", { className: "actions" }, [1, 2, 3, 4, 5].map((n) => act(`${n} star${n > 1 ? "s" : ""}`, () => post(`/help/${id}/rate`, { rating: n }), "Thank you.", "plain")))));
}
