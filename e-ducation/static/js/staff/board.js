/* The Board's single page: how every department is doing, what needs a decision. */
import { api } from "../api.js";
import { dateTime } from "../state.js";
import { h } from "../ui.js";
import { barChart } from "./charts.js";
import { chip, indicatorTile, show } from "./fmt.js";

const NAMES = { management: "Management", tech: "Tech", support: "Customer service" };

function department(key, d) {
  const r = d.report;
  return h("div", { className: "dept" },
    h("h3", null, NAMES[key], r ? chip(r.status, { green: "Report: fine", amber: "Report: watch", red: "Report: problem" }[r.status]) : chip("none", "No report yet")),
    r ? h("p", null, r.summary) : h("p", { className: "hint" }, "This department has not sent a status report."),
    r && r.risks && h("p", null, h("strong", null, "Risk: "), r.risks),
    !d.reported_this_week && h("p", { className: "bad" }, "▲ No report for this week yet"),
    h("p", { className: "pill-row" }, d.red ? chip("red", `${d.red} to act on`) : null, d.amber ? chip("amber", `${d.amber} to watch`) : null, chip("green", `${d.green} on track`)),
    h("p", null, `${d.directives_open} directive(s) open`, d.directives_overdue ? [", ", h("span", { className: "bad" }, `${d.directives_overdue} overdue`)] : ""));
}

export async function board() {
  const o = await api("/staff/board");
  const pending = o.pending;
  const asks = [
    pending.payments && `${pending.payments} payment(s) waiting for confirmation`,
    pending.payouts && `${pending.payouts} teacher payout(s) waiting`,
    pending.refunds && `${pending.refunds} refund(s) waiting for approval`].filter(Boolean);
  return h("div", null, h("h1", null, "Board overview"), h("p", { className: "hint" }, `Last 30 days. Reporting week ${o.week}.`),
    o.small_sample && h("p", { className: "alert watch" }, "The school has taught fewer than 30 lessons in this period, so rates and averages swing a lot. Read the red flags as questions to ask, not verdicts."),
    o.red_flags.length || o.incidents.length || asks.length ? h("div", null,
      h("h2", null, "Needs attention now"),
      ...o.red_flags.map((f) => h("div", { className: "alert" }, h("strong", null, `${f.label}: ${show(f.value, f.unit)}`), ` (${NAMES[f.owner]}). ${f.why}`)),
      ...o.incidents.map((i) => h("div", { className: "alert" }, h("strong", null, `Incident, ${i.severity}: ${i.title}`), ` since ${dateTime(i.created_at)}. ${i.status === "monitoring" ? "Being monitored." : "Still open."}`)),
      ...asks.map((a) => h("div", { className: "alert watch" }, a, " (Management)"))) : h("p", { className: "ok" }, "✔ Nothing is flagged red and nothing is waiting."),
    h("h2", null, "Headline indicators"), h("div", { className: "tiles4" }, o.headline.map(indicatorTile)),
    h("h2", null, "Departments"), h("div", { className: "cols three" }, Object.entries(o.departments).map(([k, d]) => department(k, d))),
    h("h2", null, "Trend"), h("div", { className: "cols two" },
      barChart({ title: "Revenue per day (MZN)", labels: o.series.labels, values: o.series.revenue, format: (v) => (v / 100).toLocaleString("en", { maximumFractionDigits: 0 }), total: o.series.revenue.reduce((a, b) => a + b, 0) }),
      barChart({ title: "Lessons taught per day", labels: o.series.labels, values: o.series.lessons, format: (v) => String(v), total: o.series.lessons.reduce((a, b) => a + b, 0) })));
}
