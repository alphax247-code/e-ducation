import { t } from "../i18n.js";
import { api, post } from "../api.js";
import { state, credits, mzn, dateTime } from "../state.js";
import { act, field, form, h, refresh, rows, toast, who } from "../ui.js";

/* After a mobile-money request the customer approves on their phone; follow the payment until it settles. */
async function follow(id, out) {
  for (let n = 0; n < 40; n++) {
    await new Promise((r) => setTimeout(r, 3000));
    if (!out.isConnected) return;
    const p = await api("/payments/" + id).catch(() => null);
    if (!p || p.status === "pending") continue;
    out.textContent = t(p.status === "confirmed" ? "Payment confirmed." : p.status === "review" ? "The school is checking this payment." : "The payment did not go through.") + (p.failure ? " " + p.failure : "");
    return refresh();
  }
  out.textContent = t("Still waiting. It is applied as soon as the payment is confirmed.");
}

function pay(purpose, extra, label, data) {
  const mode = state.config.payments_mode, phone = data.method.phone;
  const status = h("p", { className: "hint", role: "status" });
  const parts = [extra, mode === "manual" && field("Transaction ID", "reference", { required: true, minLength: 6 }),
    ["gateway", "mpesa"].includes(mode) && field("Phone number to charge", "msisdn", { type: "tel", value: phone || "", required: true, hint: "You get a request on this phone. Approve it with your PIN." })];
  const f = form(parts, label, async (values) => {
    const result = await post("/payments", { ...values, purpose });
    if (result.status === "confirmed") { toast("Payment confirmed."); return refresh(); }
    if (["gateway", "mpesa"].includes(mode)) { status.textContent = t("Request sent. Approve it on your phone."); follow(result.id, status); }
    else { toast("Sent. It is applied once the school confirms the payment."); refresh(); }
  });
  return h("div", null, f, status);
}

export async function wallet() {
  const data = await api("/wallet");
  const me = state.me;
  const note = h("p", { className: "hint" }, state.config.payments_mode === "sandbox" ? "Test mode: payments confirm instantly and no money moves." : ["gateway", "mpesa"].includes(state.config.payments_mode) ? "Pay with M-Pesa or e-Mola. The credits arrive as soon as you approve the request." : state.config.payment_instructions);
  const price = field("Credits to buy", "credits", { type: "number", min: 1, step: "0.01", value: 50, required: true, hint: t("1 credit costs {price}.", { price: mzn(state.config.credit_price) }) });
  return h("div", null, h("h1", null, "Wallet"),
    h("div", { className: "figures" },
      h("div", null, h("strong", null, credits(me.wallet)), "credits to spend"),
      h("div", null, h("strong", null, credits(me.held)), "on hold for booked lessons"),
      h("div", null, h("strong", null, credits(me.earnings)), "earned from teaching")),
    h("h2", null, "Buy study credits"), note, pay("credits", price, "Buy credits", data),
    h("h2", null, "Teacher subscription"),
    h("p", null, me.teaching ? t("Active until {when}.", { when: dateTime(me.teacher_until) }) : t("Not active."), " " + t("{price} adds 30 days.", { price: mzn(state.config.subscription_price) })),
    pay("subscription", null, "Pay subscription", data),
    me.earnings > 0 && h("p", null, act("Pay subscription from earnings", () => post("/subscription/from-earnings"), "Subscription extended.", "plain")),
    me.earnings > 0 && [h("h2", null, "Use your earnings"),
      h("p", null, t("You can withdraw {a} credits now.", { a: credits(data.withdrawable) }), data.waiting > 0 && " " + t("{w} credits were earned recently and can be withdrawn after {d} days.", { w: credits(data.waiting), d: data.hold_days })),
      data.withdrawable > 0 && form([field("Credits to withdraw", "credits", { type: "number", step: "0.01", required: true }),
        data.method.payouts ? field("Phone number to pay", "destination", { type: "tel", value: data.method.phone || "", required: true, hint: "Money sent to a number that is not yours is checked by the school first." })
          : field("Mobile money number or bank account", "destination", { required: true })],
        "Request payout", async (v) => { const r = await post("/payouts", v); toast(r.needs_review ? "Payout requested. The school will check the number first." : "Payout requested."); refresh(); }),
      form([field("Credits to move to study credits", "credits", { type: "number", step: "0.01", required: true })],
        "Move to study credits", async (v) => { await post("/earnings/to-wallet", v); toast("Moved."); refresh(); })],
    data.library.sales > 0 && h("p", { className: "hint" }, t("{n} sale(s) from the library earned you {c} credits.", { n: data.library.sales, c: credits(data.library.earned) })),
    h("h2", null, "Payments and payouts"),
    rows([...data.payments.map((p) => [p.purpose === "credits" ? t("{c} credits", { c: credits(p.credits_cents) }) : t("Subscription"), p]),
      ...data.payouts.map((p) => [t("Payout of {c} credits", { c: credits(p.credits_cents) }), p])],
      ([label, p]) => [who(label, `${mzn(p.mzn_cents)}, ${dateTime(p.created_at)}`, p.failure && " " + p.failure), h("span", { className: "tag" }, t(p.status))], "None yet."),
    h("h2", null, "Credit history"),
    rows(data.history, (x) => [who(x.memo, dateTime(x.created_at) + (x.account === "earnings" ? ", earnings" : ", study credits")),
      h("strong", null, (x.amount > 0 ? "+" : "") + credits(x.amount))], "No movements yet."));
}
