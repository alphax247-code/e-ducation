import { queue } from "../offline.js";
/* Forum: topics -> discussions -> posts. Anyone can read; members post, quote, and cite members or outsiders. */
import { api, post } from "../api.js";
import { t } from "../i18n.js";
import { dateTime, state } from "../state.js";
import { attempt, button, field, form, h, refresh, rows, toast, who } from "../ui.js";

export const TOPICS = {
  general: ["General", "Anything about learning and teaching that fits nowhere else."],
  study: ["Study habits", "How you learn, revise and stay on track."],
  teaching: ["Teaching craft", "Preparing, running and improving lessons."],
  tech: ["Technology and connection", "Devices, data costs and getting online."],
  careers: ["Careers and skills", "Using what you learn in work and business."],
  ideas: ["Ideas for e-Ducation", "What the school should do next."],
};
const topicName = (slug) => (TOPICS[slug] || [slug])[0];

const signedOut = () => h("p", { className: "hint" }, h("a", { href: "#/signin" }, "Sign in"), " ", t("to join the discussion."));

export async function forum() {
  const [cats, recent] = await Promise.all([api("/forum/categories"), api("/forum/threads")]);
  return h("div", null, h("h1", null, "Forum"), h("p", null, "Share an opinion, answer a question, or quote someone you agree or disagree with. Each topic holds its own discussions."),
    h("div", { className: "topics" }, cats.map((c) => h("a", { className: "topic", href: "#/topic/" + c.slug },
      h("strong", null, topicName(c.slug)), h("span", null, (TOPICS[c.slug] || ["", ""])[1]), h("small", null, t("{n} discussions", { n: c.threads }))))),
    h("h2", null, "Latest discussions"), threadList(recent.threads, true),
    state.me ? newThread() : signedOut());
}

const threadList = (list, showTopic) => rows(list, (x) => [
  who(h("a", { href: "#/forum/" + x.id, translate: false }, (x.pinned ? "★ " : "") + x.title),
    h("small", null, t("{n} posts", { n: x.post_count }), " · ", h("span", { translate: false }, x.author), showTopic ? " · " + t(topicName(x.category)) : "", x.locked ? " · " + t("Closed") : "")),
  h("small", null, dateTime(x.last_post_at))], "Nothing here yet.");

export async function topic(slug) {
  const search = new URLSearchParams(location.hash.split("?")[1] || "");
  const d = await api(`/forum/threads?category=${encodeURIComponent(slug)}&q=${encodeURIComponent(search.get("q") || "")}`);
  const finder = form([field("Search this topic", "q", { value: search.get("q") || "" })], "Search", (v) => { location.hash = `#/topic/${slug}?q=${encodeURIComponent(v.q)}`; });
  return h("div", null, h("p", null, h("a", { href: "#/forum" }, "All topics")), h("h1", null, topicName(slug)), h("p", null, (TOPICS[slug] || ["", ""])[1]),
    finder, threadList(d.threads, false), state.me ? newThread(slug) : signedOut());
}

function newThread(slug) {
  const cites = citeBuilder();
  return h("details", null, h("summary", null, "Start a discussion"),
    form([field("Topic", "category", { options: Object.entries(TOPICS).map(([k, v]) => [k, v[0]]), value: slug || "general" }),
      field("Title", "title", { required: true, minLength: 8, maxLength: 140, hint: "Say what it is about, in a sentence." }),
      field("Your opinion", "body", { type: "textarea", required: true, minLength: 2, maxLength: 5000 }), cites.el], "Post discussion",
      async (d) => { const r = await post("/forum/threads", { ...d, citations: cites.value() }); location.hash = "#/forum/" + r.id; }));
}

/* "Cite someone": a member found by name, or a person outside e-Ducation described by hand. */
function citeBuilder() {
  const picked = [];
  const list = h("ul", { className: "chips" });
  const redraw = () => list.replaceChildren(...picked.map((c, i) => h("li", null,
    h("span", { translate: false }, c.name), c.kind === "member" ? h("small", null, "member") : h("small", null, "outside e-Ducation"),
    h("button", { type: "button", className: "plain small", "aria-label": t("Remove citation") + ": " + c.name, onclick: () => { picked.splice(i, 1); redraw(); } }, "✕"))));
  const add = (c) => { if (picked.length >= 5) return toast("A post can cite up to 5 people.", true); picked.push(c); redraw(); };

  const results = h("div", { className: "actions" });
  const q = h("input", { type: "search", placeholder: "Type a member's name", "aria-label": "Find a member" });
  const memberQuote = h("input", { placeholder: "What they said (optional)", maxLength: 500, "aria-label": "What they said (optional)" });
  const find = button("Find member", async () => {
    if (q.value.trim().length < 2) return toast("Type at least 2 letters.", true);
    const found = await attempt(() => api("/forum/members?q=" + encodeURIComponent(q.value.trim())));
    if (!found) return;
    results.replaceChildren(...(found.length ? found.map((m) => h("button", { type: "button", className: "plain small", translate: false,
      onclick: () => { add({ kind: "member", user_id: m.id, name: m.name, quote: memberQuote.value }); results.replaceChildren(); memberQuote.value = ""; q.value = ""; } }, m.name))
      : [h("span", { className: "hint" }, "No member with that name.")]));
  }, "plain");
  const ext = { name: h("input", { maxLength: 80, "aria-label": "Their name" }), detail: h("input", { maxLength: 120, placeholder: "Who they are, for example a lecturer or an author", "aria-label": "Who they are" }),
    quote: h("textarea", { maxLength: 500, placeholder: "What they said", "aria-label": "What they said" }), url: h("input", { type: "url", placeholder: "https://… (optional)", "aria-label": "Link to the source" }) };
  const addExt = button("Add citation", () => {
    if (ext.name.value.trim().length < 2) return toast("Their name needs at least 2 characters.", true);
    add({ kind: "external", name: ext.name.value.trim(), detail: ext.detail.value.trim(), quote: ext.quote.value.trim(), source_url: ext.url.value.trim() });
    Object.values(ext).forEach((i) => { i.value = ""; });
  }, "plain");
  const el = h("details", { className: "cite" }, h("summary", null, "Cite someone"),
    h("p", { className: "hint" }, "Point to a member, or to someone who is not on e-Ducation. Add what they said and where, if you can."),
    h("fieldset", { className: "sheet" }, h("legend", null, "A member"), h("div", { className: "actions" }, q, find), results, memberQuote),
    h("fieldset", { className: "sheet" }, h("legend", null, "Someone outside e-Ducation"), ext.name, ext.detail, ext.quote, ext.url, addExt), list);
  return { el, value: () => picked.map(({ kind, user_id, name, detail, quote, source_url }) => ({ kind, user_id, name, detail, quote, source_url })), reset: () => { picked.length = 0; redraw(); } };
}

const safeLink = (u) => /^https?:\/\//.test(u);

function postView(p, d, onQuote) {
  if (p.hidden) return h("article", { className: "post hidden-post" }, h("p", { className: "hint" }, "A moderator removed this post."));
  return h("article", { className: "post", id: "p" + p.id },
    h("header", null, h("strong", { translate: false }, p.author), h("small", null, " · " + dateTime(p.created_at) + (p.edited_at ? " · " + t("edited") : ""))),
    p.quote_text && h("blockquote", null, h("cite", { translate: false }, p.quote_author), h("p", { translate: false, className: "pre" }, p.quote_text)),
    h("p", { translate: false, className: "pre" }, p.body),
    p.citations.length > 0 && h("ul", { className: "cites" }, p.citations.map((c) => h("li", null,
      h("strong", { translate: false }, c.name), " ", h("small", null, c.kind === "member" ? t("member") : t("outside e-Ducation") + (c.detail ? ": " : "")), c.kind === "external" && c.detail && h("small", { translate: false }, c.detail),
      c.quote && h("q", { translate: false }, c.quote),
      c.source_url && (safeLink(c.source_url) ? h("a", { href: c.source_url, target: "_blank", rel: "noopener noreferrer nofollow ugc" }, "Source") : null)))),
    state.me && h("div", { className: "actions" },
      !d.thread.locked && h("button", { type: "button", className: "plain small", onclick: () => onQuote(p) }, "Quote"),
      p.user_id !== state.me.id && h("button", { type: "button", className: "plain small", onclick: async () => {
        const reason = prompt(t("Why should a moderator look at this post?"));
        if (reason) await attempt(() => post(`/forum/posts/${p.id}/report`, { reason }), "Thank you. A moderator will look at it.");
      } }, "Report")));
}

export async function discussion(id) {
  const page = Number(new URLSearchParams(location.hash.split("?")[1] || "").get("page") || 1);
  const d = await api(`/forum/threads/${id}?page=${page}`);
  let quoting = null;
  const box = h("div", null);
  const cites = citeBuilder();
  const nonce = () => crypto.randomUUID().slice(0, 18);
  let key = nonce();
  const draw = () => {
    if (!state.me) return box.replaceChildren(signedOut());
    if (d.thread.locked) return box.replaceChildren(h("p", { className: "hint" }, "This discussion is closed to new replies."));
    const chip = quoting && h("p", { className: "quoting" }, t("Quoting"), " ", h("strong", { translate: false }, quoting.author), " ",
      h("button", { type: "button", className: "plain small", onclick: () => { quoting = null; draw(); } }, "Remove quote"));
    box.replaceChildren(h("h2", null, "Add to the discussion"),
      form([chip, field("Your reply", "body", { type: "textarea", required: true, minLength: 2, maxLength: 5000 }), cites.el], "Post reply", async (v, f) => {
        const payload = { body: v.body, quote_post_id: quoting?.id, citations: cites.value(), nonce: key };
        try { await post(`/forum/threads/${id}/posts`, payload); } catch (e) { if (e.status) throw e; queue(`/forum/threads/${id}/posts`, payload); }   // same nonce on retry means no double post
        key = nonce(); quoting = null; cites.reset(); f.reset(); refresh();
      }));
  };
  draw();
  const onQuote = (p) => { quoting = p; draw(); box.scrollIntoView({ behavior: "smooth" }); box.querySelector("textarea")?.focus(); };
  const pager = d.pages > 1 && h("p", { className: "actions" }, Array.from({ length: d.pages }, (_, i) => h("a", { className: "button small " + (i + 1 === page ? "" : "plain"), href: `#/forum/${id}?page=${i + 1}` }, String(i + 1))));
  return h("div", null, h("p", null, h("a", { href: "#/topic/" + d.thread.category }, topicName(d.thread.category))),
    h("h1", { translate: false }, d.thread.title), h("p", { className: "hint" }, t("Started by {name}", { name: d.thread.author }), d.thread.locked ? " · " + t("Closed") : ""),
    h("div", { className: "posts" }, d.posts.map((p) => postView(p, d, onQuote))), pager, box);
}
