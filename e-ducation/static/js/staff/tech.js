import { api, post } from "../api.js";
import { dateTime } from "../state.js";
import { act, field, form, h, refresh, rows, table, toast, who } from "../ui.js";
import { chip } from "./fmt.js";

const bytes = (n) => n > 2 ** 30 ? (n / 2 ** 30).toFixed(1) + " GB" : (n / 2 ** 20).toFixed(1) + " MB";
const span = (s) => s > 86400 ? `${Math.floor(s / 86400)} d ${Math.floor((s % 86400) / 3600)} h` : `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;

export async function tech(me) {
  const [health, rec, quality, incidents] = await Promise.all([api("/staff/tech/health"), api("/staff/tech/reconcile"), api("/staff/tech/quality"), api("/staff/incidents")]);
  const ops = me.department === "tech";
  const jobAge = health.jobs_last ? Math.floor(Date.now() / 1000) - health.jobs_last : null;
  const figure = (label, value, status) => h("div", { className: "kpi" }, h("span", { className: "label" }, label), h("span", { className: "value" }, value), status && h("div", null, chip(status)));
  const failed = rec.checks.filter((c) => !c.ok).length;
  return h("div", null, h("h1", null, "Tech"),
    h("div", { className: "tiles4" },
      figure("Time since restart", span(health.uptime)),
      figure("In class now", `${health.rooms.people} in ${health.rooms.rooms} room(s)`),
      figure("Errors in 24 hours", String(health.errors_24h), health.errors_24h === 0 ? "green" : health.errors_24h < 10 ? "amber" : "red"),
      figure("Disk free", `${bytes(health.disk_free)} of ${bytes(health.disk_total)}`, health.disk_free / health.disk_total > 0.25 ? "green" : health.disk_free / health.disk_total > 0.1 ? "amber" : "red"),
      figure("Background jobs", jobAge == null ? "Not run yet" : `Last ran ${jobAge} s ago`, jobAge != null && jobAge < 120 ? "green" : "red"),
      figure("Video relay (TURN)", health.turn_configured ? "Set up" : "Not set up", health.turn_configured ? "green" : "red"),
      figure("Payments mode", health.payments_mode, health.payments_mode === "sandbox" ? "red" : "green")),
    health.payments_mode === "sandbox" && h("div", { className: "alert" }, "Payments are in test mode: anyone can credit themselves for free. Switch PAYMENTS_MODE to manual before real students use the school."),
    !health.turn_configured && h("div", { className: "alert watch" }, "No relay server is configured, so students on many mobile networks will not get video."),
    h("h2", null, "Ledger check ", failed ? chip("red", `${failed} problem(s)`) : chip("green", "All balanced")),
    rows(rec.checks, (c) => [who(c.name, c.detail), h("span", { className: c.ok ? "ok" : "bad" }, c.ok ? "✔ OK" : "✖ Failed")], ""),
    h("h2", null, "Class connection quality, last 14 days"),
    quality.length ? table(["Lesson", "Date", "Students", "Average level", "Packet loss", "Delay", "On slides or sound"],
      quality.map((q) => [q.title, dateTime(q.starts_at), q.students, q.tier, q.loss == null ? "" : q.loss + "%", q.rtt == null ? "" : Math.round(q.rtt) + " ms", `${q.samples ? Math.round(100 * q.low / q.samples) : 0}%`])) : h("p", { className: "empty" }, "No classes measured yet."),
    h("h2", null, "Incidents"),
    ops || me.department === "support" ? h("details", null, h("summary", null, "Open an incident"), form([
      field("What is wrong", "title", { required: true }), field("Severity", "severity", { options: [["minor", "Minor: small annoyance"], ["major", "Major: many users affected"], ["critical", "Critical: school cannot run"]] }),
      field("Who is affected and how", "impact", { type: "textarea", required: true })], "Open incident", async (d) => { await post("/staff/incidents", d); toast("Incident opened. The Board can see it."); refresh(); })) : null,
    rows(incidents, (i) => {
      const update = h("input", { "aria-label": "Update", placeholder: "Update for the Board" });
      const status = h("select", { "aria-label": "Status" }, ["open", "monitoring", "resolved"].map((s) => h("option", { value: s, selected: s === i.status }, s)));
      return [who(`${i.title} (${i.severity})`, i.impact, ...i.updates.map((u) => h("div", { className: "hint" }, `${dateTime(u.created_at)}, ${u.name}: ${u.body}`))),
        h("div", { className: "actions" }, chip(i.status === "resolved" ? "green" : i.severity === "minor" ? "amber" : "red", i.status),
          ops && [update, status, act("Post update", () => post(`/staff/incidents/${i.id}/update`, { body: update.value, status: status.value }), "Update posted.")])];
    }, "No incidents recorded."),
    h("h2", null, "Storage and backups"),
    h("p", null, `Database ${bytes(health.db_bytes)}, uploaded files ${bytes(health.files_bytes)}, recordings ${bytes(health.recordings_bytes)}.`),
    ops && h("p", null, act("Back up the database now", () => post("/staff/tech/backup"), "Backup saved on the server.", "plain")),
    h("p", { className: "hint" }, health.backups.length ? "Latest backups: " + health.backups.join(", ") + ". Copy them off the server regularly." : "No backups yet."),
    h("h2", null, "Recent errors"),
    rows(health.errors, (e) => [who(e.message, `${e.path}, ${dateTime(e.created_at)}`)], "No errors recorded."));
}
