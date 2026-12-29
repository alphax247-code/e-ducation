/* Your account: children (for guardians), certificates, and your data. Plus the public certificate check. */
import { api, post } from "../api.js";
import { t } from "../i18n.js";
import { act, field, form, h, refresh, rows, table, toast, who } from "../ui.js";
import { forgetPrivate } from "../offline.js";

const day = (e) => new Date(e * 1000).toLocaleDateString();

export async function account() {
  const [links, certs, kids] = await Promise.all([api("/my/guardianships"), api("/my/certificates"), api("/my/children")]);
  const pending = links.filter((x) => x.status === "pending");
  return h("div", null, h("h1", null, "Account"),
    pending.length > 0 && [h("h2", null, "Guardian requests"), rows(pending, (x) => [who(x.student, `${x.school}${x.relation ? " · " + x.relation : ""}`),
      h("div", { className: "actions" }, act("Accept", () => post(`/guardianships/${x.id}/decide`, { decision: "accept" }), "You can now see this student's progress."),
        act("Decline", () => post(`/guardianships/${x.id}/decide`, { decision: "decline" }), "Declined.", "plain"))], "")],
    kids.length > 0 && [h("h2", null, "Your children"), kids.map((k) => h("div", { className: "sheet" }, h("h3", { translate: false }, k.student), h("p", { className: "hint", translate: false }, k.school + (k.class_name ? " · " + k.class_name : "") + (k.term ? " · " + k.term : "")),
      table(["Subject", "Final mark", "Attendance"], k.rows.map((x) => [x.subject, x.final ?? "–", x.attendance == null ? "–" : x.attendance + "%"])),
      h("p", null, t("Average"), ": ", k.average ?? "–", " · ", t(k.passed ? "Passing" : "Not yet passing")),
      k.remarks.length > 0 && rows(k.remarks, (x) => who(x.author, x.note), ""),
      act("Stop following", () => post(`/guardianships/${k.guardianship}/end`), "Stopped.", "plain")))],
    h("h2", null, "Certificates"),
    rows(certs, (c) => [who(c.title, `${c.final}% · ${day(c.issued_at)}${c.revoked ? " · " + t("Withdrawn") : ""}`),
      h("a", { className: "button small ghost", href: "#/verify/" + c.code }, "Open")], "Finish a course with a passing average to earn a certificate."),
    h("h2", null, "Your data"), h("p", { className: "hint" }, "Download everything we hold about you, or close your account. Closing erases your name, email and phone. Lesson records and posts stay but no longer name you."),
    h("p", null, h("a", { className: "button ghost", href: "/api/me/export", download: "my-e-ducation-data.json" }, "Download my data")),
    form([field("Your password", "password", { type: "password", required: true, autocomplete: "current-password" }), field("Type: delete my account", "confirm", { required: true })],
      "Delete my account", async (v) => { await post("/me/delete", v); forgetPrivate(); toast("Your account is closed."); location.hash = "#/"; location.reload(); }));
}

export async function claimButton(courseId) {
  return act("Get my certificate", async () => { const r = await post(`/courses/${courseId}/certificate`); location.hash = "#/verify/" + r.code; }, "Certificate ready.");
}

export async function verify(code) {
  let c = null;
  try { c = await api("/verify/" + encodeURIComponent(code)); } catch { /* shown below */ }
  if (!c) return h("div", { className: "sheet" }, h("h1", null, "Certificate not found"), h("p", null, "No certificate has this code. Check the code and try again."));
  return h("div", { className: "certificate sheet" }, h("p", { className: c.valid ? "tag" : "tag bad" }, t(c.valid ? "Valid" : "Withdrawn")),
    h("h1", { translate: false }, c.student), h("p", null, "completed"), h("h2", { translate: false }, c.title), h("p", { translate: false }, `${c.subject} · ${c.teacher}`),
    h("p", null, t("Final average"), ": ", c.final + "%", " · ", day(c.issued_at)), h("p", { className: "hint" }, t("Code"), ": ", h("code", null, c.code)),
    h("p", { className: "noprint" }, h("button", { type: "button", onclick: () => print() }, "Print")));
}
