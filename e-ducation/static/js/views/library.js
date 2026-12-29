import { offlineButton } from "../offline.js";
import { t } from "../i18n.js";
import { api, post } from "../api.js";
import { state, credits } from "../state.js";
import { refresh } from "../ui.js";
import { button, check, field, form, h, toast, attempt } from "../ui.js";

const RIGHTS = [["own", "I wrote it"], ["public_domain", "It is in the public domain"], ["open_licence", "Its open licence allows sharing"], ["permission", "I have the owner's written permission"]];

const CLASS = { original: "Original work", translation: "Verified translation", rights_bound: "Sold for the rights holder", third_party: "Free: written by someone else" };

/* The author's own controls: price, or a claim that a transcribed or translated work is theirs. */
function owner(i) {
  if (!i.mine) return null;
  if (i.rights_class === "third_party") {
    return h("details", null, h("summary", null, "I translated this work"),
      h("p", { className: "hint" }, "Works by other authors are free in the library and earn nothing. If you made a genuine translation, staff can verify it so that you earn from it."),
      form([field("Original work (title, author, year)", "source_work", { required: true }), field("Original language", "source_language", { required: true }),
        field("How can we check it?", "evidence", { type: "textarea", required: true, minLength: 20, hint: "For example: where the original can be found and which pages match." }),
        check("I made this translation myself.", "declare")], "Ask for verification", async (v) => { await post(`/library/${i.id}/translation`, v); toast("Sent for review."); refresh(); }));
  }
  if (i.rights_class === "rights_bound") return h("p", { className: "hint" }, "This work is sold for its rights holder. You do not earn from it.");
  const state_ = i.review?.status === "pending" || i.pricing === "pending";
  return h("div", null, state_ && h("p", { className: "hint" }, "Your price is waiting for review."),
    form([field("Price in credits (0 makes it free)", "price", { type: "number", min: 0, step: "0.01", value: i.price_cents / 100, required: true,
      hint: t("You receive {p}% of each sale. The first prices are checked by staff.", { p: 100 - state.config.library_fee })})], "Set price", async (v) => {
      const r = await post(`/library/${i.id}/price`, v); toast(r.status === "in_review" ? "Sent for review." : "Price saved."); refresh(); }));
}

function entry(item) {
  const detail = h("div", null);
  const show = () => attempt(async () => {
      const i = await api("/library/" + item.id);
      detail.replaceChildren(h("div", null, h("p", null, i.description || "No description."), h("p", { className: "hint" }, CLASS[i.rights_class]),
        i.holder && h("p", { className: "hint" }, t("Rights holder: {name}", { name: i.holder })), owner(i),
        h("div", { className: "actions" },
          i.owned ? [h("a", { className: "button", href: `/api/library/${i.id}/download` }, "Download"), offlineButton(`/api/library/${i.id}/download`)]
            : button(t("Buy for {c} credits", { c: credits(i.price_cents) }), async () => { if (await attempt(() => post(`/library/${i.id}/buy`), "Added to your library.")) show(); }),
          button("Report a problem", async () => {
            const reason = prompt("What is wrong with this work? (for example, it is copied or you own the rights)");
            if (reason) await attempt(() => post(`/library/${i.id}/report`, { reason }), "Report sent to the administrator.");
          }, "plain"))));
  });
  const open = button("Details", () => detail.firstChild ? detail.replaceChildren() : show(), "plain");
  return h("li", null, h("div", { className: "who" }, h("strong", null, item.title),
    t("{ext}, {kb} KB, sought {n} time(s)", { ext: item.ext.toUpperCase(), kb: Math.ceil(item.size / 1024), n: item.relevance }),
    item.collection === "original" && h("span", { className: "tag" }, "Original student work"),
    item.for_sale && !item.owned && h("span", { className: "tag" }, t("{c} credits", { c: credits(item.price_cents) })), detail), open);
}

/* Nest the already-sorted list as year > category > subject > author. */
function shelves(items) {
  const out = h("div", { className: "shelf" });
  let last = {}, list;
  for (const i of items) {
    const newYear = i.year !== last.year;
    const newCategory = newYear || i.category !== last.category;
    const newSubject = newCategory || i.subject.toLowerCase() !== last.subject.toLowerCase();
    const newAuthor = newSubject || i.author.toLowerCase() !== last.author.toLowerCase();
    if (newYear) out.append(h("h2", null, String(i.year)));
    if (newSubject) out.append(h("h3", null, `${t(i.category)}: ${i.subject}`));
    if (newAuthor) { list = h("ul", { className: "rows" }); out.append(h("h4", null, i.author), list); }
    list.append(entry(i));
    last = i;
  }
  return out;
}

export async function library() {
  const results = h("div", null);
  const first = await api("/library");
  const draw = (items, byDemand) => results.replaceChildren(!items.length ? h("p", { className: "empty" }, "No works match. Add one below.")
    : byDemand ? h("ul", { className: "rows" }, items.map((i) => { const e = entry(i); e.querySelector(".who").append(h("div", { className: "hint" }, `${i.author}, ${i.year}, ${i.subject}`)); return e; }))
      : shelves(items));
  draw(first.items);
  const any = (label, values) => [["", label], ...values.map(String)];
  const filters = form([
    field("Search", "q"), field("Year", "year", { options: any("All years", [...first.facets.year].reverse()) }),
    field("Category", "category", { options: any("All categories", first.facets.category) }),
    field("Subject", "subject", { options: any("All subjects", first.facets.subject) }),
    field("Author", "author", { options: any("All authors", first.facets.author) }),
    field("Collection", "collection", { options: [["", "Everything"], ["original", "Original student work"], ["publication", "Books and manuscripts"]] }),
    field("Order", "sort", { options: [["", "Shelf order"], ["demand", "Most sought"]] }),
  ], "Show", async (data) => draw((await api("/library?" + new URLSearchParams(data))).items, data.sort === "demand"));
  filters.className = "filters";

  const collection = field("Collection", "collection", { options: [["publication", "Book or manuscript"], ["original", "My original work"]] });
  const author = field("Author", "author");
  const rights = field("Why may you share it?", "rights", { options: RIGHTS });
  collection.addEventListener("change", (e) => { author.hidden = rights.hidden = e.target.value === "original"; });
  const upload = form([
    collection, field("File", "file", { type: "file", required: true, accept: ".pdf,.epub,.mobi,.djvu,.txt,.md,.docx,.odt,.png,.jpg,.jpeg,.zip" }),
    field("Title", "title", { required: true }), author,
    field("Year of the work", "year", { type: "number", min: 1000, value: new Date().getFullYear(), required: true }),
    field("Category", "category", { options: state.config.categories }), field("Subject", "subject", { required: true }),
    field("Description", "description", { type: "textarea" }), rights,
    check("I confirm I have the right to share this file with the school.", "declare"),
  ], "Add to library", async (_, el) => {
    await api("/library", { form: new FormData(el) });
    toast("Added to the library.");
    el.reset(); author.hidden = rights.hidden = false;
    draw((await api("/library")).items);
  });
  return h("div", null, h("h1", null, "Central library"), h("details", null, h("summary", null, "Add a book, manuscript or your own work"), upload), filters, results);
}
