/* The public front door: the school day on a chalkboard, what the school does, what it costs, what is new. */
import { api } from "../api.js";
import { lang, t } from "../i18n.js";
import { credits, dateTime, mzn, state } from "../state.js";
import { h } from "../ui.js";
import { faqs } from "./faq.js";

const SAMPLE = [["07:30", "Algebra for Grade 9"], ["09:00", "Português para negócios"], ["11:30", "Photography basics"], ["14:00", "Excel for small shops"], ["16:30", "Beekeeping, first year"]];

export async function landing() {
  const c = state.config;
  const [news, forum] = await Promise.all([api("/announcements?lang=" + lang).catch(() => []), api("/forum/threads").catch(() => ({ threads: [] }))]);
  const period = ([time, title], i) => h("li", { className: i === 2 ? "taken" : "" }, h("time", null, time), h("strong", { translate: false }, title), i === 2 && h("span", { className: "tag live" }, "Live now"));

  return h("div", { className: "landing" },
    h("section", { className: "board hero" },
      h("h1", null, "Learn from a teacher. Teach what you know."),
      h("p", null, "e-Ducation is a virtual school for independent instructors: live classes, tests, a shared library, and a seat for every student."),
      h("ol", { className: "periods", "aria-label": "A sample school day" }, SAMPLE.map(period)),
      h("p", { className: "caption" }, "A sample day on the board. Real days fill up with your own lessons."),
      h("div", { className: "actions" }, h("a", { className: "button chalk", href: "#/signup" }, "Create an account"), h("a", { className: "button ghost", href: "#/signin" }, "Sign in"))),

    news.length > 0 && h("section", null, h("h2", null, "News from the school"),
      h("ul", { className: "rows" }, news.slice(0, 3).map((n) => h("li", null, h("div", { className: "who" }, h("strong", { translate: false }, (n.pinned ? "★ " : "") + n.title),
        h("span", { translate: false, className: "pre" }, n.body)), h("small", null, dateTime(n.created_at)))))),

    h("section", { className: "ruled" },
      h("h2", null, "How it works"),
      h("div", { className: "cols" },
        h("div", null, h("h3", null, "Students"), h("p", null, "Buy credits, reserve a seat, and pay only for lessons you attend. Your work can join the Library as original material.")),
        h("div", null, h("h3", null, "Teachers"), h("p", null, t("Subscribe for {price} a month, create a course, plan each lesson and publish it. You keep {share}% of every lesson fee.", { price: mzn(c.subscription_price), share: c.teacher_share }))),
        h("div", null, h("h3", null, "On weak connections"), h("p", null, "Sound comes first. When the network struggles, the picture steps down to slides or stills instead of freezing the class."))),
      h("p", { className: "hint" }, t("Credits cost {price} MZN each. A lesson is billed only after you were present for {pct}% of it.", { price: credits(c.credit_price), pct: c.billable_percent }))),

    h("section", null, h("h2", null, "Talk it over"),
      forum.threads.length
        ? h("ul", { className: "rows" }, forum.threads.slice(0, 4).map((x) => h("li", null, h("div", { className: "who" }, h("a", { href: "#/forum/" + x.id, translate: false }, x.title), h("small", null, t("{n} posts", { n: x.post_count }))))))
        : h("p", { className: "empty" }, "No discussions yet. Be the first to start one."),
      h("p", null, h("a", { href: "#/forum" }, "Open the forum"))),

    h("section", null, h("h2", null, "Quick answers"),
      h("div", null, faqs().slice(0, 4).map(({ q, a }) => h("details", null, h("summary", null, q), h("p", null, a)))),
      h("p", null, h("a", { href: "#/help" }, "See all questions or chat with us"), c.staff_online && h("span", { className: "tag online" }, "Support is online"))));
}
