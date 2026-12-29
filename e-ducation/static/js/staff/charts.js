/* One-series bar chart in plain SVG: one hue, hover tooltips, and a table for screen readers. */
import { h, table } from "../ui.js";

const NS = "http://www.w3.org/2000/svg";
const svg = (tag, attrs, ...kids) => {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
  el.append(...kids);
  return el;
};

export function barChart({ title, labels, values, format, total }) {
  const max = Math.max(...values, 1), W = 300, H = 96, gap = 2, bar = (W - gap * (values.length - 1)) / values.length;
  const chart = svg("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", role: "img", "aria-label": `${title}: ${format(total)} in total` },
    svg("line", { x1: 0, x2: W, y1: H - 0.5, y2: H - 0.5 }),
    ...values.map((v, i) => {
      const height = v ? Math.max(3, (v / max) * (H - 6)) : 0;
      return svg("rect", { x: i * (bar + gap), y: H - height, width: bar, height, rx: Math.min(3, bar / 2) },
        svg("title", null, `${labels[i]}: ${format(v)}`));
    }));
  return h("div", { className: "chart" }, h("h3", null, title), h("span", { className: "big" }, format(total)), chart,
    h("div", { className: "axis" }, h("span", null, labels[0]), h("span", null, `Highest day ${format(max)}`), h("span", null, labels.at(-1))),
    h("details", null, h("summary", null, "Show as a table"), table(["Day", title], labels.map((l, i) => [l, format(values[i])]))));
}
