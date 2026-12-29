import { api, post } from "../api.js";
import { credits, dateTime, mzn } from "../state.js";
import { act, check, field, form, h, refresh, rows, toast, who } from "../ui.js";

const KINDS = [["author", "Author"], ["publisher", "Publisher"], ["estate", "Estate"], ["agency", "Agency"]];
const CLASSES = { original: "Original work", translation: "Verified translation", rights_bound: "Sold for the rights holder", third_party: "Free: written by someone else" };

export async function rightsDesk(me) {
  const d = await api("/staff/rights");
  const canAct = ["support", "management"].includes(me.department), money = me.department === "management";
  const holderOptions = [["", "No rights holder"], ...d.holders.filter((x) => x.active).map((x) => [x.id, x.name])];

  const review = (r) => {
    const note = h("input", { "aria-label": "Note for the decision", placeholder: "Note (required to reject)" });
    const holder = r.kind === "translation" && field("Is the original still under copyright? Choose its holder", "holder_id", { options: holderOptions });
    const decide = (decision, done, cls) => act(decision === "approve" ? "Approve" : "Reject",
      () => post(`/staff/rights/${r.id}`, { decision, note: note.value, holder_id: holder ? holder.querySelector("select").value : undefined }), done, cls);
    return [who(r.kind === "price" ? `${r.title}: ${credits(r.price_cents)} credits` : `${r.title}: translation claimed`,
      `${r.requester}, ${dateTime(r.created_at)}. `, r.kind === "translation" && h("p", null, `${r.source_work} (${r.source_language}). ${r.evidence}`),
      h("a", { href: `/api/staff/rights/${r.id}/file` }, "Open the file")),
      canAct ? h("div", { className: "actions" }, holder, note, decide("approve", "Decision saved."), decide("reject", "Decision saved.", "plain")) : h("span", { className: "hint" }, "Support decides")];
  };

  const addHolder = form([field("Name", "name", { required: true }), field("Kind", "kind", { options: KINDS }), field("Contact", "contact"), field("Country", "country"),
    field("Agreement reference", "agreement", { required: true, hint: "The contract or letter that lets the school sell and pay for this work." }),
    field("Where to pay", "destination", { hint: "Phone or bank details used for payouts." })], "Add rights holder",
    async (v) => { await post("/staff/rights/holders", v); toast("Rights holder added."); refresh(); });

  const classify = form([field("Library work number", "item", { type: "number", min: 1, required: true }),
    field("Classify as", "rights_class", { options: [["rights_bound", "Belongs to a rights holder (sold, holder is paid)"], ["third_party", "Written by someone else (free, nobody earns)"]] }),
    field("Rights holder (when sold)", "holder_id", { options: holderOptions }), field("Price in credits (when sold)", "price", { type: "number", min: 0, step: "0.01" }),
    field("Holder share in percent", "holder_percent", { type: "number", min: 1, max: 100, value: 100 }),
    field("Reason", "note", { required: true, minLength: 5 }),
    h("label", { className: "check" }, h("input", { type: "checkbox", name: "claw_back", value: "yes" }), "Move the uploader's earnings from this work to the holder")],
    "Save classification", async (v) => {
      const out = await post(`/staff/library/${v.item}/classify`, { ...v, claw_back: v.claw_back === "yes", holder_id: v.holder_id || undefined });
      toast(out.moved_cents ? `Moved ${credits(out.moved_cents)} credits to the holder.` : "Saved."); refresh(); });

  return h("div", null, h("h1", null, "Rights desk"),
    h("p", { className: "hint" }, "Only a work its uploader made can earn. Everything else is free, unless its rights holder has an agreement with the school; then the holder is paid."),
    h("h2", null, "Reviews waiting"), rows(d.reviews, review, "Nothing waiting."),
    h("h2", null, "Works under complaint"),
    rows(d.disputed, (w) => [who(`#${w.id} ${w.title}`, CLASSES[w.rights_class]), canAct ? act("Resume sales", () => post(`/staff/library/${w.id}/dispute`, { disputed: false }), "Sales resumed.", "plain") : null], "None."),
    canAct && [h("h2", null, "Classify a work"), classify],
    h("h2", null, "Rights holders"),
    rows(d.holders, (x) => [who(`${x.name} (${x.kind})`, `${x.agreement}. Owed: ${credits(x.balance)} credits${x.active ? "" : ". Agreement stopped"}`),
      h("div", { className: "actions" },
        money && x.active && x.balance > 0 && (() => { const c = h("input", { type: "number", min: 1, step: 1, "aria-label": "Credits to pay", value: Math.floor(x.balance / 100) });
          return [c, act("Request payout", () => post(`/staff/rights/holders/${x.id}/payout`, { credits: c.value }), "Payout requested.")]; })(),
        canAct && act(x.active ? "Stop agreement" : "Restore", () => post(`/staff/rights/holders/${x.id}/active`, { active: !x.active }), "Saved.", "plain"))], "None yet."),
    canAct && addHolder,
    h("h2", null, "Holder payouts"), h("p", { className: "hint" }, "Send the money first, then mark it paid."),
    rows(d.payouts, (p) => [who(p.name, `${mzn(p.mzn_cents)} to ${p.destination}, asked ${dateTime(p.created_at)}`),
      money ? h("div", { className: "actions" }, act("Mark as paid", () => post(`/staff/rights/payouts/${p.id}`, { decision: "paid" }), "Payout recorded."),
        act("Decline", () => post(`/staff/rights/payouts/${p.id}`, { decision: "rejected" }), "Returned to the holder.", "plain")) : h("span", { className: "hint" }, "Management decides")], "Nothing waiting."));
}
