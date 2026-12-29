import { api, post } from "./api.js";
import { state, credits } from "./state.js";
import { LANGS, lang, pick, setLanguage, t } from "./i18n.js";
import { h, toast } from "./ui.js";
import { signIn } from "./views/auth.js";
import { landing } from "./views/landing.js";
import { home } from "./views/home.js";
import { catalogue, teach } from "./views/courses.js";
import { course } from "./views/course.js";
import { classroom } from "./views/classroom.js";
import { register, watch } from "./views/lesson.js";
import { assessment } from "./views/assessment.js";
import { marking, newAssessment } from "./views/marking.js";
import { library } from "./views/library.js";
import { wallet } from "./views/wallet.js";
import { help } from "./views/help.js";
import { forum, topic, discussion } from "./views/forum.js";
import { plan } from "./views/planner.js";
import { notices } from "./views/notices.js";
import { schools, school } from "./views/schools.js";
import { report, transcript } from "./views/school_extras.js";
import { account, verify } from "./views/account.js";
import { start as startOffline, forgetPrivate } from "./offline.js";

const routes = { "": home, courses: catalogue, teach, course, class: classroom, register, watch,
  assessment, marking, "new-assessment": newAssessment, library, wallet, help, forum: (id) => (id ? discussion(id) : forum()),
  topic, plan, notices, schools, school, account, verify,
  report: (rest) => report(...rest.split("/").map(Number)), transcript: (rest) => transcript(...rest.split("/").map(Number)) };
/* Open to people who are not signed in. */
const entered = () => { location.hash = "#/"; render(); };
const open = { "": landing, signin: () => signIn(entered, "signin"), signup: () => signIn(entered, "signup"), recover: () => signIn(entered, "recover"),
  help, forum: routes.forum, topic, verify };

const top_ = document.getElementById("top");
const view = document.getElementById("view");
let cleanup = null;
let turn = 0;

function languagePicker() {
  const select = h("select", { "aria-label": "Language", className: "lang" },
    Object.entries(LANGS).map(([code, name]) => h("option", { value: code, selected: code === lang }, name)));
  select.addEventListener("change", async () => {
    await setLanguage(select.value);
    if (state.me) post("/me/language", { language: select.value }).catch(() => {});
    render();
startOffline();
  });
  return select;
}

function header(name) {
  const link = (hash, label) => h("a", { href: "#/" + hash, "aria-current": name === hash ? "page" : null }, label);
  top_.replaceChildren(h("a", { href: "#/", className: "brand", translate: false }, "e-Ducation"));
  if (!state.me) {
    top_.append(h("nav", null, link("forum", "Forum"), link("help", "Help")), languagePicker(),
      h("a", { href: "#/signin", className: "button small ghost" }, "Sign in"), h("a", { href: "#/signup", className: "button small chalk" }, "Create an account"));
    return;
  }
  const unread = state.me.unread || 0;
  top_.append(
    h("nav", null, link("", "Today"), link("courses", "Courses"), link("teach", "Teach"), link("library", "Library"), link("forum", "Forum"),
      link("schools", "Schools"), link("wallet", "Wallet"), link("account", "Account"), link("help", "Help"),
      h("a", { href: "#/", onclick: async (e) => { e.preventDefault(); await post("/logout"); forgetPrivate(); location.hash = "#/"; render(); } }, "Sign out")),
    languagePicker(),
    h("a", { href: "#/notices", className: "bell", "aria-label": unread ? t("{n} unread notifications", { n: unread }) : t("Notifications") }, "🔔", unread > 0 && h("span", { className: "count" }, String(unread))),
    h("a", { href: "#/wallet", className: "balance" }, t("{c} credits", { c: credits(state.me.wallet) })));
}

async function render() {
  const mine = ++turn;
  cleanup?.();
  cleanup = null;
  const [name = "", ...more] = location.hash.replace(/^#\/?/, "").split("?")[0].split("/");
  const rest = more.join("/");
  try {
    state.config ??= await api("/config");
    state.me = await api("/me");
    if (mine === turn && !state.langSet) { state.langSet = true; if (pick(state.me?.language) !== lang) await setLanguage(pick(state.me?.language)); }
    header(name);
    const guestPage = open[name];
    if (!state.me && !guestPage) { location.hash = "#/signin"; return; }
    const page = state.me ? await (routes[name] || home)(rest) : await guestPage(rest);
    if (mine !== turn) return page.cleanup?.();
    view.className = name === "class" ? "wide" : "";
    view.replaceChildren(page);
    cleanup = page.cleanup || null;
    document.title = "e-Ducation";
  } catch (error) {
    if (mine !== turn) return;
    toast(error.message, true);
    view.replaceChildren(h("div", null, h("h1", null, "This page could not open"), h("p", null, error.message), h("a", { href: "#/" }, "Go to today")));
  }
}

await setLanguage(pick());
addEventListener("hashchange", () => { render(); scrollTo(0, 0); });
addEventListener("edu:refresh", async () => { const y = scrollY; await render(); scrollTo(0, y); });
render();
startOffline();
