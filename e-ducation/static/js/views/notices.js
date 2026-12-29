/* Notifications: what changed and what is coming, newest first. */
import { api, post } from "../api.js";
import { t } from "../i18n.js";
import { dateTime, state } from "../state.js";
import { h, rows } from "../ui.js";

const TEXT = {
  plan_published: "New plan for {lesson} ({course}), {when}.",
  plan_updated: "The plan for {lesson} ({course}) was updated.",
  rescheduled: "{lesson} ({course}) moved from {was} to {when}.",
  reminder: "Coming up: {lesson} ({course}), {when}.",
  plan_missing: "{lesson} starts {when} and has no published plan yet.",
  forum_cited: "{by} cited you in the discussion {thread}.",
  forum_quoted: "{by} quoted you in the discussion {thread}.",
};

export async function notices() {
  const list = await api("/notifications");
  await post("/notifications/read", { ids: "all" });
  if (state.me) state.me.unread = 0;
  return h("div", null, h("h1", null, "Notifications"),
    rows(list, (n) => [h("div", { className: "who" }, h("a", { href: n.link || "#/", translate: false, className: n.read_at ? "" : "unread" }, t(TEXT[n.kind] || n.kind, n.params)),
      n.params.objectives && h("small", { translate: false }, n.params.objectives)), h("small", null, dateTime(n.created_at))], "Nothing new. Lesson plans, changes and reminders will appear here."));
}
