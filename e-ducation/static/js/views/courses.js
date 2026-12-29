import { t } from "../i18n.js";
import { api, post } from "../api.js";
import { state, credits, mzn, dateTime } from "../state.js";
import { field, form, h, rows, who, toast } from "../ui.js";

export async function catalogue() {
  const results = h("div", null);
  const search = async (data = {}) => {
    const list = await api("/courses?" + new URLSearchParams(data));
    results.replaceChildren(rows(list, (c) => [
      who(h("a", { href: "#/course/" + c.id }, c.title), t("{subject}, {level}, in {language}. Taught by {teacher}.", { subject: c.subject, level: t(c.level), language: c.language, teacher: c.teacher })),
      h("span", null, t("{c} credits a lesson", { c: credits(c.price_cents) }))], "No courses match. Try another word or category."));
  };
  await search();
  const filters = form([field("Search", "q", { placeholder: "Title, subject or teacher" }),
    field("Category", "category", { options: [["", "All categories"], ...state.config.categories] })], "Search", search);
  filters.className = "filters";
  return h("div", null, h("h1", null, "Courses"), filters, results);
}

export function teach() {
  const intro = h("div", null, h("h1", null, "Create a course"));
  if (!state.me.teaching) {
    intro.append(h("div", { className: "sheet" },
      h("p", null, t("Teaching needs a subscription of {price} for 30 days. You keep {share}% of every lesson fee.", { price: mzn(state.config.subscription_price), share: state.config.teacher_share })),
      h("a", { className: "button", href: "#/wallet" }, "Subscribe in your wallet")));
    return intro;
  }
  intro.append(h("p", null, t("Subscription active until {when}. Fill this in for each new subject you teach.", { when: dateTime(state.me.teacher_until) })),
    form([
      field("Course title", "title", { required: true, maxLength: 120 }),
      field("Subject", "subject", { required: true, maxLength: 80 }),
      field("Category", "category", { options: state.config.categories }),
      field("Level", "level", { options: ["Beginner", "Primary", "Secondary", "University", "Professional"] }),
      field("Teaching language", "language", { required: true, value: "Português" }),
      field("What students will learn", "description", { type: "textarea", required: true, minLength: 20 }),
      field("Your experience with this subject", "experience", { type: "textarea", required: true, minLength: 20, hint: "Qualifications, work or practice that prepares you to teach it." }),
      field("Syllabus", "syllabus", { type: "textarea", required: true, minLength: 20 }),
      field("Credits per lesson", "price", { type: "number", min: "0.01", step: "0.01", required: true }),
      field("Seats per lesson", "capacity", { type: "number", min: 1, max: 20, value: 15, required: true }),
    ], "Create course", async (data) => {
      const made = await post("/courses", data);
      toast("Course created. Now schedule its first lesson.");
      location.hash = "#/course/" + made.id;
    }));
  return intro;
}
