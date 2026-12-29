import { h } from "../ui.js";

const n = (v, d = 0) => Number(v).toLocaleString("en", { maximumFractionDigits: d, minimumFractionDigits: d });

export function show(value, unit) {
  if (value == null) return "No data yet";
  return { mzn: `${n(value / 100, 2)} MZN`, credits: `${n(value / 100, 2)} credits`, pct: `${n(value, 1)}%`,
    hours: `${n(value, 1)} h`, ms: `${n(value)} ms`, count: n(value), level: n(value, 1), score: n(value, 1) }[unit] ?? String(value);
}

const WORDS = { green: ["✔", "On track"], amber: ["▲", "Watch"], red: ["✖", "Act now"], none: ["–", "No target"] };
export const chip = (status, label) => h("span", { className: "chip " + status }, WORDS[status][0] + " " + (label || WORDS[status][1]));

/* Change against the previous period, in words (direction is not good or bad on its own). */
export function was(ind) {
  if (ind.prev == null || ind.value == null) return "";
  if (ind.prev === 0) return ind.value === 0 ? "No change" : "Up from none";
  const change = ((ind.value - ind.prev) / Math.abs(ind.prev)) * 100;
  return `${change >= 0 ? "Up" : "Down"} ${n(Math.abs(change))}% on the period before`;
}

export const indicatorTile = (ind) => h("div", { className: "kpi" },
  h("span", { className: "label" }, ind.label), h("span", { className: "value" }, show(ind.value, ind.unit)),
  h("div", null, chip(ind.status)), h("span", { className: "was" }, was(ind) || ind.why));
