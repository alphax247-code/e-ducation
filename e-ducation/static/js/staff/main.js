import { api, post } from "../api.js";
import { state } from "../state.js";
import { h, toast } from "../ui.js";
import { login, setup } from "./login.js";
import { board } from "./board.js";
import { kpi } from "./kpi.js";
import { finance } from "./finance.js";
import { rightsDesk } from "./rights.js";
import { schoolsDesk } from "./schools.js";
import { tech } from "./tech.js";
import { queue, ticket, users, libraryReports } from "./support.js";
import { directives, reports } from "./work.js";
import { people, audit } from "./people.js";
import { chats, chatroom, announcements, moderation } from "./community.js";

const MENU = {
  board: [["", "Overview"], ["kpi", "Indicators"], ["finance", "Money"], ["rights", "Rights desk"], ["schools", "Schools"], ["tech", "Tech"], ["tickets", "Help desk"], ["directives", "Directives"], ["reports", "Reports"], ["chat", "Live chat"], ["announcements", "Announcements"], ["forum", "Forum"], ["people", "Staff"], ["audit", "Audit"]],
  management: [["kpi", "Indicators"], ["finance", "Money"], ["rights", "Rights desk"], ["schools", "Schools"], ["tech", "Tech"], ["tickets", "Help desk"], ["directives", "Directives"], ["reports", "Reports"], ["chat", "Live chat"], ["announcements", "Announcements"], ["forum", "Forum"], ["people", "Staff"], ["audit", "Audit"]],
  tech: [["tech", "Tech"], ["tickets", "Help desk"], ["directives", "Directives"], ["reports", "Reports"]],
  support: [["", "Help desk"], ["chat", "Live chat"], ["announcements", "Announcements"], ["forum", "Forum"], ["users", "Users"], ["library", "Library reports"], ["rights", "Rights desk"], ["schools", "Schools"], ["tech", "Quality"], ["directives", "Directives"], ["reports", "Reports"]],
};
const HOME = { board: "board", management: "kpi", tech: "tech", support: "queue" };
const top = document.getElementById("top");
const view = document.getElementById("view");
let me = null, turn = 0, cleanup = null;

function header(current) {
  top.replaceChildren(h("a", { href: "#/", className: "brand" }, "e-Ducation", h("small", null, "Staff")));
  if (!me?.verified) return;
  top.append(h("nav", null, MENU[me.department].map(([hash, label]) => h("a", { href: "#/" + hash, "aria-current": current === hash ? "page" : null }, label)),
    h("a", { href: "#/", onclick: async (e) => { e.preventDefault(); await post("/staff/logout"); me = null; render(); } }, "Sign out")),
    h("span", { className: "balance" }, `${me.name}, ${me.department}`));
}

async function render() {
  const mine = ++turn;
  cleanup?.(); cleanup = null;
  try {
    state.config ??= await api("/config");
    me = await api("/staff/me");
    header("");
    let page;
    if (!me) page = login(render);
    else if (!me.verified) page = await setup(render);
    else {
      const [name = "", id] = location.hash.replace(/^#\/?/, "").split("/");
      const route = name || (me.department === "support" ? "queue" : me.department === "board" ? "board" : HOME[me.department]);
      header(name);
      const pages = { board: () => board(), kpi: () => kpi(), finance: () => finance(me), rights: () => rightsDesk(me), schools: () => schoolsDesk(me), tech: () => tech(me), queue: () => queue(me), tickets: () => queue(me),
        ticket: () => ticket(id, me), users: () => users(id, me), user: () => users(id, me), library: () => libraryReports(me), chat: () => chats(me), chatroom: () => chatroom(id, me), announcements: () => announcements(me), forum: () => moderation(me),
        directives: () => directives(me), reports: () => reports(me), people: () => people(me), audit: () => audit() };
      page = await (pages[route] || pages[HOME[me.department]])();
    }
    if (mine === turn) { view.replaceChildren(page); cleanup = page.cleanup || null; } else page.cleanup?.();
  } catch (error) {
    if (mine !== turn) return;
    if (error.status === 401) { me = null; return view.replaceChildren(login(render)); }
    toast(error.message, true);
    view.replaceChildren(h("h1", null, "This page could not open"), h("p", null, error.message));
  }
}

addEventListener("hashchange", () => { render(); scrollTo(0, 0); });
addEventListener("edu:refresh", async () => { const y = scrollY; await render(); scrollTo(0, y); });
render();
