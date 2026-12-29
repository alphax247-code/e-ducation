/* Management: every indicator, grouped, with the period before for comparison. */
import { api } from "../api.js";
import { button, h, refresh, table } from "../ui.js";
import { barChart } from "./charts.js";
import { chip, indicatorTile, show, was } from "./fmt.js";

let days = 30, group = null;

export async function kpi() {
  const { scorecard, series } = await api("/staff/kpi?days=" + days);
  const names = Object.keys(scorecard.groups);
  const lessons = scorecard.groups.Marketplace.find((i) => i.key === "lessons").value;
  group = names.includes(group) ? group : names[0];
  const count = (name, s) => scorecard.groups[name].filter((i) => i.status === s).length;
  const periodBar = h("div", { className: "tabs", role: "group", "aria-label": "Period" },
    [7, 30, 90].map((d) => h("button", { type: "button", "aria-pressed": String(d === days), onclick: () => { days = d; refresh(); } }, `Last ${d} days`)));
  const tabs = h("div", { className: "tabs", role: "group", "aria-label": "Indicator group" }, names.map((name) =>
    h("button", { type: "button", "aria-pressed": String(name === group), onclick: () => { group = name; refresh(); } },
      name, count(name, "red") ? ` ✖${count(name, "red")}` : count(name, "amber") ? ` ▲${count(name, "amber")}` : "")));
  const sum = (k) => series[k].reduce((a, b) => a + b, 0);
  const fmtMoney = (v) => (v / 100).toLocaleString("en", { maximumFractionDigits: 0 });
  return h("div", null, h("h1", null, "Performance indicators"),
    h("p", { className: "hint" }, "Live from the school's ledger and records. ✖ means act now, ▲ means watch. Charts show the last 30 days."),
    lessons < 30 && h("p", { className: "alert watch" }, `Only ${lessons} lesson(s) in this period, so rates and averages swing a lot.`),
    periodBar,
    h("div", { className: "cols two" },
      barChart({ title: "Revenue per day (MZN)", labels: series.labels, values: series.revenue, format: fmtMoney, total: sum("revenue") }),
      barChart({ title: "New accounts per day", labels: series.labels, values: series.signups, format: String, total: sum("signups") }),
      barChart({ title: "Lessons taught per day", labels: series.labels, values: series.lessons, format: String, total: sum("lessons") }),
      barChart({ title: "Help tickets per day", labels: series.labels, values: series.tickets, format: String, total: sum("tickets") })),
    h("h2", null, "Indicators"), tabs,
    h("div", { className: "tiles4" }, scorecard.groups[group].map(indicatorTile)),
    h("details", null, h("summary", null, "Show this group as a table"),
      table(["Indicator", "Now", "Before", "Status", "What it tells you"], scorecard.groups[group].map((i) =>
        [i.label, show(i.value, i.unit), i.prev == null ? "" : show(i.prev, i.unit), chip(i.status), i.why]))));
}
