/* DOM helpers. Text is always inserted as text nodes, never parsed as HTML.
   Fixed interface text is translated here; pass translate:false for text people wrote. */
import { t } from "./i18n.js";
const LABELLED = new Set(["placeholder", "title", "aria-label", "alt"]);

export function h(tag, props, ...children) {
  const el = document.createElement(tag);
  const own = props?.translate === false;
  for (const [key, raw] of Object.entries(props || {})) {
    if (raw === false || raw == null) continue;
    const value = LABELLED.has(key) && !own ? t(raw) : raw;
    if (key === "translate") el.setAttribute("translate", "no");
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key in el && key !== "list") el[key] = value;
    else el.setAttribute(key, value);
  }
  el.append(...children.flat(3).filter((c) => c !== false && c != null).map((c) => (typeof c === "string" && !own ? t(c) : c)));
  return el;
}

export function toast(message, bad = false) {
  const note = h("div", { className: bad ? "bad" : "" }, message);   // h() translates known sentences
  document.getElementById("toast").append(note);
  setTimeout(() => note.remove(), 5000);
}

export async function attempt(work, done) {
  try { const result = await work(); if (done) toast(done); return result ?? true; }
  catch (error) { toast(error.message, true); return false; }
}

export const refresh = () => dispatchEvent(new Event("edu:refresh"));

export function button(label, onclick, className = "") {
  const el = h("button", { type: "button", className }, label);
  el.addEventListener("click", async () => { el.disabled = true; try { await onclick(el); } finally { el.disabled = false; } });
  return el;
}

/* Run an action, confirm it with a toast and redraw the page. */
export const act = (label, work, done, className) =>
  button(label, async () => { if (await attempt(work, done)) refresh(); }, className);

let ids = 0;
export function field(label, name, { type = "text", options, hint, ...props } = {}) {
  const id = "f" + ++ids;
  let input;
  if (options) input = h("select", { id, name, ...props }, options.map((o) => {
    const [value, text] = Array.isArray(o) ? o : [o, o];
    return h("option", { value }, text);
  }));
  else if (type === "textarea") input = h("textarea", { id, name, ...props });
  else input = h("input", { id, name, type, ...props });
  if (props.value != null) input.value = props.value;
  return h("div", null, h("label", { htmlFor: id }, label), input, hint && h("p", { className: "hint" }, hint));
}

export const check = (label, name) =>
  h("label", { className: "check" }, h("input", { type: "checkbox", name, value: "yes", required: true }), label);

export function form(parts, submitLabel, onsubmit) {
  const send = h("button", { type: "submit" }, submitLabel);
  const el = h("form", null, parts, send);
  el.addEventListener("submit", async (event) => {
    event.preventDefault();
    send.disabled = true;
    try { await onsubmit(Object.fromEntries(new FormData(el)), el); }
    catch (error) { toast(error.message, true); }
    finally { send.disabled = false; }
  });
  return el;
}

export const rows = (items, render, empty) =>
  items.length ? h("ul", { className: "rows" }, items.map((i) => h("li", null, render(i)))) : h("p", { className: "empty" }, empty);

export const who = (title, ...lines) => h("div", { className: "who" }, h("strong", null, title), lines);

export const table = (heads, body) => h("div", { className: "scroll" }, h("table", null,
  h("thead", null, h("tr", null, heads.map((x) => h("th", null, x)))),
  h("tbody", null, body.map((r) => h("tr", null, r.map((c) => h("td", null, c)))))));
