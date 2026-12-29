/* Sign-up, sign-in and password recovery. Email AND phone are required everywhere, each confirmed with its own code. */
import { post } from "../api.js";
import { state } from "../state.js";
import { lang, t } from "../i18n.js";
import { field, form, h, toast } from "../ui.js";

const contact = (data = {}) => [
  field("Email", "email", { type: "email", required: true, autocomplete: "email", value: data.email }),
  field("Phone number", "phone", { type: "tel", required: true, autocomplete: "tel", inputMode: "tel", value: data.phone,
    hint: t("Include your country code, for example +{cc} 84 123 4567. Without one we assume +{cc}.", { cc: state.config.country_code }) }),
];

const code = (label, name) => field(label, name, { required: true, inputMode: "numeric", autocomplete: "one-time-code",
  pattern: "[0-9]{6}", maxLength: 6, minLength: 6, hint: "6 digits." });

/* Two code boxes plus a resend button for each channel, with a short cooldown so nobody hammers the senders. */
function resendButtons(who, purpose) {
  const make = (channel, label) => {
    const b = h("button", { type: "button", className: "plain small" }, label);  // translated by h()
    let left = 0, timer;
    const tick = () => { b.disabled = left > 0; b.textContent = left > 0 ? `${t(label)} (${left})` : t(label); };
    b.addEventListener("click", async () => {
      left = 60; tick(); clearInterval(timer);
      timer = setInterval(() => { left -= 1; tick(); if (left <= 0) clearInterval(timer); }, 1000);
      try { await post("/register/resend", { ...who, channel, purpose }); toast("A new code is on its way."); }
      catch (e) { toast(e.message, true); }
    });
    return b;
  };
  return h("div", { className: "actions" }, make("email", "Send a new email code"), make("phone", "Send a new text code"));
}

export function signIn(done, start = "signin") {
  const page = h("div", { className: "portal" });
  const draw = (mode, data = {}) => {
    const go = (m, d) => () => draw(m, d);
    const switcher = (label, m) => h("button", { type: "button", className: "plain", onclick: go(m, data) }, label);
    let body;

    if (mode === "signin") body = [h("h1", null, "Sign in"),
      form([...contact(data), field("Password", "password", { type: "password", required: true, autocomplete: "current-password" })], "Sign in",
        async (d) => { await post("/login", d); done(); }),
      h("p", null, switcher("Forgot your password?", "recover"), " ", switcher("Create a new account", "signup"))];

    else if (mode === "signup") body = [h("h1", null, "Create your account"),
      h("p", null, "One account lets you learn and teach. We confirm your email and your phone, so you will enter two short codes."),
      form([field("Full name", "name", { required: true, autocomplete: "name", maxLength: 80, value: data.name }), ...contact(data),
        field("Password", "password", { type: "password", required: true, minLength: 8, autocomplete: "new-password", hint: "At least 8 characters." }),
        h("label", { className: "check" }, h("input", { type: "checkbox", name: "accept", value: "yes", required: true }),
          "I agree to the school rules: lessons are paid with credits, and recordings belong to the teacher and the students who attended.")],
        "Create account", async (d) => {
          const { name, email, phone } = d;
          const r = await post("/register", { ...d, language: lang });
          draw("verify", { email: r.email || email, phone: r.phone || phone, name });
        }),
      h("p", null, switcher("I already have an account", "signin"), " ", switcher("I already have my codes", "verify"))];

    else if (mode === "verify") body = [h("h1", null, "Confirm your email and phone"),
      h("p", null, data.email ? t("We sent one code to {email} and one to {phone}. Both are needed. Codes work for 10 minutes.", { email: data.email, phone: data.phone })
        : t("Enter the email and phone you signed up with, then both codes.")),
      form([...(data.email ? [] : contact(data)), code("Email code", "email_code"), code("Text message code", "phone_code")], "Confirm and continue",
        async (d) => { await post("/register/verify", { email: data.email, phone: data.phone, ...d }); done(); }),
      resendButtons({ email: data.email, phone: data.phone }, "signup"),
      h("p", { className: "hint" }, "Nothing arrived? Check spam, confirm the phone has signal, then ask for a new code.")];

    else if (mode === "recover") body = [h("h1", null, "Recover your password"),
      h("p", null, "Enter the email and phone number on the account. If they match, we send a code to each."),
      form(contact(data), "Send codes", async (d) => { await post("/recover/start", d); draw("reset", d); }),
      h("p", null, switcher("Back to sign in", "signin"))];

    else body = [h("h1", null, "Choose a new password"),
      h("p", null, "If the details matched an account, two codes are on their way: one by email, one by text message."),
      form([code("Email code", "email_code"), code("Text message code", "phone_code"),
        field("New password", "new_password", { type: "password", required: true, minLength: 8, autocomplete: "new-password", hint: "At least 8 characters." })], "Save new password",
        async (d) => { await post("/recover/finish", { ...data, ...d }); toast("Password changed. Sign in with the new one."); draw("signin", data); }),
      resendButtons(data, "recover")];

    page.replaceChildren(h("div", { className: "sheet portal-card" }, ...body));
  };
  draw(start);
  return page;
}
