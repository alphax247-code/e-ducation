/* Translation: English text is the key. A missing entry shows the English, so nothing breaks while a language is incomplete. */
export const LANGS = { en: "English", pt: "Português", es: "Español", fr: "Français", ar: "العربية", zh: "中文", sw: "Kiswahili" };
const LOCALE = { en: "en-GB", pt: "pt-PT", es: "es", fr: "fr", ar: "ar-u-nu-latn", zh: "zh-CN", sw: "sw" };
const RTL = new Set(["ar"]);
let dict = {};
export let lang = "en";
export const missing = new Set();

const safe = (fn, fallback) => { try { return fn(); } catch { return fallback; } };

export function pick(preferred) {
  const wanted = [safe(() => localStorage.getItem("edu_lang")), preferred, ...(navigator.languages || [navigator.language])]
    .filter(Boolean).map((c) => String(c).slice(0, 2).toLowerCase());
  return wanted.find((c) => c in LANGS) || "en";
}

export async function setLanguage(code) {
  lang = code in LANGS ? code : "en";
  dict = {};
  if (lang !== "en") {
    try { dict = await (await fetch(`/static/i18n/${lang}.json`)).json(); } catch { dict = {}; }
  }
  safe(() => localStorage.setItem("edu_lang", lang));
  document.documentElement.lang = lang;
  document.documentElement.dir = RTL.has(lang) ? "rtl" : "ltr";
}

export const locale = () => LOCALE[lang];

export function t(text, params) {
  if (typeof text !== "string" || !text) return text;
  let out = dict[text];
  if (out === undefined) { out = text; if (lang !== "en") missing.add(text); }
  return params ? out.replace(/\{(\w+)\}/g, (m, k) => (k in params ? params[k] : m)) : out;
}

/* Words from the server (errors) are translated when they match a known sentence. */
export const tServer = (text) => t(text);
globalThis.__missing = missing;
