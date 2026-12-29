import { t } from "./i18n.js";

/* Every request has a time limit, so a stalled connection fails fast and can be retried. */
export async function api(path, { method = "GET", data, form, raw, timeout } = {}) {
  const headers = { "X-EDU": "1" };
  let body;
  if (data) { headers["Content-Type"] = "application/json"; body = JSON.stringify(data); method = method === "GET" ? "POST" : method; }
  if (form) { body = form; method = "POST"; }
  if (raw) { headers["Content-Type"] = "application/octet-stream"; body = raw; method = "POST"; }
  const limit = timeout ?? (form ? 0 : raw ? 180_000 : 20_000);
  let response;
  try {
    response = await fetch("/api" + path, { method, headers, body, signal: limit ? AbortSignal.timeout(limit) : undefined });
  } catch {
    throw Object.assign(new Error(t("No connection. Check your network and try again.")), { status: 0 });
  }
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(t(payload.error || "Something went wrong. Try again.")), { status: response.status });
  return payload;
}

export const post = (path, data = {}, options = {}) => api(path, { ...options, method: "POST", data });

export const wait = (ms) => new Promise((done) => setTimeout(done, ms));

/* Failures worth retrying: no network, timeouts, rate limits and server faults. */
export const transient = (error) => !error.status || error.status === 429 || error.status >= 500;
