import { api, post } from "../api.js";
import { field, form, h, toast } from "../ui.js";

export function login(done) {
  const page = h("div", { className: "login" });
  let creds = null;
  const credentials = () => page.replaceChildren(h("h1", null, "Staff sign in"),
    h("p", { className: "hint" }, "For e-Ducation staff only. This is not the school app."),
    form([field("Work email", "email", { type: "email", required: true, autocomplete: "username" }),
      field("Password", "password", { type: "password", required: true, autocomplete: "current-password" })], "Continue", async (data) => {
      creds = data;
      try { done(await post("/staff/login", data)); }
      catch (error) { if (error.status === 401 && /code/i.test(error.message)) return code(); throw error; }
    }));
  const code = () => page.replaceChildren(h("h1", null, "Enter your code"),
    h("p", null, "Open your authenticator app and type the 6-digit code for e-Ducation."),
    form([field("6-digit code", "code", { required: true, inputmode: "numeric", autocomplete: "one-time-code", maxLength: 6 })], "Sign in",
      async (data) => done(await post("/staff/login", { ...creds, ...data }))));
  credentials();
  return page;
}

export async function setup(done) {
  const { secret } = await post("/staff/2fa/start");
  return h("div", { className: "login" }, h("h1", null, "Set up two-step sign-in"),
    h("p", null, "Staff accounts can reach money and private data, so each sign-in needs a code from an authenticator app."),
    h("p", null, "In your authenticator app (Google Authenticator, Authy, Microsoft Authenticator), add an account by typing this key:"),
    h("code", { className: "secret" }, secret),
    form([field("Code shown in the app", "code", { required: true, inputmode: "numeric", maxLength: 6 })], "Turn on",
      async (data) => { done(await post("/staff/2fa/confirm", data)); toast("Two-step sign-in is on."); }));
}
