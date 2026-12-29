import { locale } from "./i18n.js";
export const state = { me: null, config: null };

export const credits = (cents) => (cents / 100).toLocaleString(locale(), { maximumFractionDigits: 2 });
export const mzn = (cents) => (cents / 100).toLocaleString(locale(), { minimumFractionDigits: 2 }) + " MZN";

const format = (epoch, options) =>
  new Intl.DateTimeFormat(locale(), { timeZone: state.config.timezone, ...options }).format(epoch * 1000);

export const dateTime = (epoch) => format(epoch, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
export const clock = (epoch) => format(epoch, { hour: "2-digit", minute: "2-digit" });
export const day = (epoch) => format(epoch, { weekday: "long", day: "numeric", month: "long" });
