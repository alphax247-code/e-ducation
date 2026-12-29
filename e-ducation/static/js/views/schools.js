/* Schools: join or enlist, then one page per school that shows each person what their role may see and do. */
import { api, post } from "../api.js";
import { t } from "../i18n.js";
import { credits, dateTime, state } from "../state.js";
import { planCard, termsSection, reportLinks } from "./school_extras.js";
import { act, check, field, form, h, refresh, rows, table, toast, who } from "../ui.js";

const ROLES = { board: "Board", director: "Director", vice_director: "Vice-director", clerk: "Clerk", subject_director: "Subject director",
  class_director: "Class director", teacher: "Teacher", student: "Student" };
const roleOptions = (list) => list.map((r) => [r, ROLES[r]]);
const LEAD = ["board", "director", "vice_director"];
const STATUS = { pending: "Waiting for certification", certified: "Certified", rejected: "Not certified", suspended: "Suspended" };

export async function schools() {
  const [mine, dir] = await Promise.all([api("/my/schools"), api("/schools/directory")]);
  const join = form([field("School", "school", { options: dir.map((s) => [s.id, `${s.name} (${s.country})`]), required: true }),
    field("I am a", "role", { options: roleOptions(["teacher", "clerk", "student"]) }),
    field("Location", "location_id", { options: dir.flatMap((s) => s.locations.map((l) => [l.id, `${s.name}: ${l.name}`])) })],
    "Ask to join", async (v) => { await post(`/schools/${v.school}/join`, { role: v.role, location_id: Number(v.location_id) }); toast("Request sent. Someone of higher authority will decide."); refresh(); });
  const enlist = form([field("School name", "name", { required: true }), field("Kind of school", "kind", { hint: "For example primary, secondary, technical or university." }),
    field("Country", "country", { required: true }), field("Students you expect", "predicted_students", { type: "number", min: 1, required: true, hint: "Your fee follows the plan that holds this many students." }), field("First location", "location", { required: true, hint: "The campus or branch you will start with." }),
    field("Registration or licence number", "registration_no", { required: true }), field("Authority that certified the school", "authority", { required: true, hint: "For example the Ministry of Education." }),
    field("School email", "contact_email", { type: "email", required: true }), field("School phone", "contact_phone", { type: "tel", required: true }),
    field("Anything else we should know", "notes", { type: "textarea" })], "Enlist my school",
    async (v) => { const r = await post("/schools", { ...v, predicted_students: Number(v.predicted_students) }); toast("Sent. You can use the school once the e-Ducation team certifies it."); location.hash = "#/school/" + r.id; });
  return h("div", null, h("h1", null, "Schools"),
    h("p", null, "Certified schools run their own people, classes and library here. Students keep their account and can still use all of e-Ducation."),
    h("h2", null, "Your schools"),
    rows(mine, (s) => [who(h("a", { href: "#/school/" + s.id, translate: false }, s.name), t(ROLES[s.role]) + (s.status === "pending" ? " · " + t(s.invited ? "Invitation" : "Waiting for approval") : "")),
      s.invited ? h("div", { className: "actions" }, act("Accept", () => post(`/schools/${s.id}/members/${s.member_id}/decide`, { decision: "approve" }), "Welcome.", ""),
        act("Decline", () => post(`/schools/${s.id}/members/${s.member_id}/decide`, { decision: "reject" }), "Declined.", "plain")) : null], "You are not part of a school yet."),
    dir.length > 0 && [h("h2", null, "Join a school"), join], h("h2", null, "Enlist a school"),
    h("p", { className: "hint" }, "You become the school's first Board member. Staff check the registration before the school can start."), enlist);
}

const standing = { passing: "Passing", at_risk: "At risk", unknown: "No results yet" };

function overview(d) {
  const o = d.overview, r = o.role;
  if (r === "student") return [h("h2", null, "My courses"), rows(o.courses || [], (c) => [who(h("a", { href: "#/course/" + c.id }, c.title), c.subject,
    c.gradebook.final != null ? " · " + t("Average {n}%", { n: c.gradebook.final }) : "")], "No courses yet.")];
  if (r === "teacher") return [h("h2", null, "My classes"), rows(o.assignments || [], (a) => [who(`${a.subject}, ${a.class}`, t("{n} students", { n: a.students }), a.average != null ? " · " + t("Average {n}%", { n: a.average }) : ""),
    a.course_id ? h("a", { className: "button plain", href: "#/course/" + a.course_id }, "Open course") : openCourse(d, a)], "You have no classes yet. A director or your subject director assigns them.")];
  if (r === "class_director") return [h("h2", null, "My classes"), (o.classes || []).map((c) => h("div", null, h("h3", null, c.name, c.average != null ? ` · ${t("Average {n}%", { n: c.average })}` : ""),
    table(["Student", "Average", "Attendance", "Standing"], c.students.map((s) => [s.name, s.final ?? "", s.attendance != null ? s.attendance + "%" : "", t(standing[s.standing])]))))];
  if (r === "subject_director") return [h("h2", null, "My subjects"), (o.subjects || []).map((s) => h("div", null, h("h3", null, s.name, s.average != null ? ` · ${t("Average {n}%", { n: s.average })}` : ""),
    table(["Teacher", "Class", "Students", "Average", "Attendance"], s.classes.map((c) => [c.teacher, c.class, c.students, c.average ?? "", c.attendance != null ? c.attendance + "%" : ""]))))];
  const people = Object.entries(o.people || {}).map(([k, n]) => `${t(ROLES[k])}: ${n}`).join(" · ");
  return [h("h2", null, "The school today"), h("p", { className: "hint" }, people),
    r === "clerk" && h("p", { className: "hint" }, "Clerks see who is where and who needs attention. Marks stay with teachers and directors."),
    table(r === "clerk" ? ["Class", "Location", "Students", "Attendance", "At risk", "Low attendance"] : ["Class", "Location", "Students", "Average", "Attendance", "At risk"],
      (o.classes || []).map((c) => r === "clerk" ? [c.name, c.location, c.students, c.attendance != null ? c.attendance + "%" : "", c.at_risk, c.attendance_alerts]
        : [c.name, c.location, c.students, c.average ?? "", c.attendance != null ? c.attendance + "%" : "", c.at_risk])),
    r === "clerk" && (o.classes || []).filter((c) => c.roster?.length).map((c) => h("details", null, h("summary", null, `${c.name} (${c.students})`),
      table(["Student", "Attendance", "Standing"], c.roster.map((s) => [s.name, s.attendance != null ? s.attendance + "%" : "", t(standing[s.standing])]))))];
}

const openCourse = (d, a) => h("details", null, h("summary", null, "Open the course"), form([field("Course title", "title", { required: true }),
  field("Category", "category", { options: state.config.categories }), field("Level", "level", { required: true }), field("Language", "language", { required: true }),
  field("Description", "description", { type: "textarea", required: true, minLength: 20 }), field("Syllabus", "syllabus", { type: "textarea", required: true, minLength: 20 })],
  "Open course", async (v) => { const r = await post(`/schools/${d.school.id}/teaching/${a.id}/course`, v); location.hash = "#/course/" + r.id; }));

function chart(d) {
  const by = Object.fromEntries(d.chart.map((m) => [m.id, m]));
  const name = (id) => by[id]?.name || "";
  const board = d.chart.filter((m) => m.role === "board");
  return [h("div", null, h("h3", null, "Board"), table(["Person", "Role"], board.map((m) => [m.name, t(ROLES.board)]))), ...d.locations.map((l) => h("div", null, h("h3", null, l.name, l.address ? ` · ${l.address}` : ""),
    table(["Person", "Role", "Class", "Reports to"], d.chart.filter((m) => m.location_id === l.id && m.role !== "student").map((m) => [m.name, t(ROLES[m.role]), m.class || "",
      [...(m.reports_to || []), ...(m.also_reports_to || [])].map(name).filter(Boolean).join(", ")]))))];
}

function manage(d) {
  const me = d.me, lead = LEAD.includes(me.role), people = d.chart || [];
  const of = (role) => people.filter((m) => m.role === role).map((m) => [m.id, m.name]);
  const loc = me.role === "board" ? field("Location", "location_id", { options: d.locations.map((l) => [l.id, l.name]) }) : null;
  const num = (v, ...k) => { for (const x of k) if (v[x]) v[x] = Number(v[x]); return v; };
  const sections = [];
  if (me.role === "board") sections.push(h("details", null, h("summary", null, "Add a location"),
    form([field("Name", "name", { required: true }), field("Address", "address")], "Add location", async (v) => { await post(`/schools/${d.school.id}/locations`, v); toast("Location added."); refresh(); })));
  if (d.requests?.length) sections.push(h("h2", null, "Waiting for your decision"), rows(d.requests, (r) => [who(`${r.name}`, t(ROLES[r.role])),
    h("div", { className: "actions" }, act("Approve", () => post(`/schools/${d.school.id}/members/${r.id}/decide`, { decision: "approve" }), "Approved."),
      act("Decline", () => post(`/schools/${d.school.id}/members/${r.id}/decide`, { decision: "reject" }), "Declined.", "plain"))], ""));
  if (lead || me.role === "clerk") {
    const allowed = { board: ["board", "director", "vice_director", "clerk", "subject_director", "class_director", "teacher", "student"],
      director: ["vice_director", "clerk", "subject_director", "class_director", "teacher", "student"],
      vice_director: ["clerk", "subject_director", "class_director", "teacher", "student"], clerk: ["teacher", "student"] }[me.role];
    sections.push(h("details", null, h("summary", null, "Invite a person"), form([field("Their e-Ducation email", "email", { type: "email", required: true }), field("Role", "role", { options: roleOptions(allowed) }), loc],
      "Invite", async (v) => { await post(`/schools/${d.school.id}/appoint`, num(v, "location_id")); toast("Invitation sent. They need to accept."); refresh(); })));
  }
  if (lead) {
    sections.push(h("details", null, h("summary", null, "Classes and subjects"),
      form([field("Class name", "name", { required: true }), loc], "Add class", async (v) => { await post(`/schools/${d.school.id}/classes`, num(v, "location_id")); toast("Class added."); refresh(); }),
      form([field("Subject name", "name", { required: true })], "Add subject", async (v) => { await post(`/schools/${d.school.id}/subjects`, v); toast("Subject added."); refresh(); }),
      d.subjects.length && of("subject_director").length ? form([field("Subject", "sub", { options: d.subjects.map((s) => [s.id, s.name]) }), field("Subject director", "member_id", { options: of("subject_director") })],
        "Set subject director", async (v) => { await post(`/schools/${d.school.id}/subjects/${v.sub}/director`, num({ member_id: v.member_id }, "member_id")); toast("Saved."); refresh(); }) : null,
      d.classes.length && of("class_director").length ? form([field("Class", "cls", { options: d.classes.map((c) => [c.id, c.name]) }), field("Class director", "member_id", { options: of("class_director") })],
        "Add class director", async (v) => { await post(`/schools/${d.school.id}/classes/${v.cls}/directors`, num({ member_id: v.member_id }, "member_id")); toast("Saved."); refresh(); }) : null));
  }
  if (lead || me.role === "clerk") {
    const students = people.length ? [] : [];
    sections.push(h("details", null, h("summary", null, "Place a student in a class"), d.classes.length ? form([field("Student", "member", { options: (d.students || []).map((s) => [s.id, s.name]) }), field("Class", "class_id", { options: d.classes.map((c) => [c.id, c.name]) })],
      "Place student", async (v) => { await post(`/schools/${d.school.id}/members/${v.member}`, { class_id: Number(v.class_id) }); toast("Saved."); refresh(); }) : h("p", { className: "hint" }, "Add a class first.")));
  }
  if (lead || me.role === "subject_director") {
    sections.push(h("details", null, h("summary", null, "Assign a teacher to a subject and class"), d.subjects.length && d.classes.length ? form([field("Teacher", "member_id", { options: of("teacher") }),
      field("Subject", "subject_id", { options: d.subjects.map((s) => [s.id, s.name]) }), field("Class", "class_id", { options: d.classes.map((c) => [c.id, c.name]) })],
      "Assign", async (v) => { await post(`/schools/${d.school.id}/teaching`, num(v, "member_id", "subject_id", "class_id")); toast("Assigned."); refresh(); }) : h("p", { className: "hint" }, "Add subjects and classes first.")));
  }
  return sections;
}

function money(d) {
  if (!LEAD.slice(0, 2).includes(d.me.role)) return null;
  return [h("h2", null, "School credits"), h("p", null, t("Earned from library sales to people outside the school: {c} credits.", { c: credits(d.balance || 0) })),
    d.balance > 0 && form([field("Credits to withdraw", "credits", { type: "number", step: "0.01", required: true }), field("Mobile money number or bank account", "destination", { required: true })],
      "Request payout", async (v) => { await post(`/schools/${d.school.id}/payouts`, v); toast("Payout requested."); refresh(); }),
    d.me.role === "board" && form([h("label", { className: "check" }, h("input", { type: "checkbox", name: "library_pays", value: "yes", checked: !!d.school.library_pays }),
      "Pay for members' purchases from the central library out of school credits")], "Save", async (v) => { await post(`/schools/${d.school.id}/settings`, { library_pays: v.library_pays === "yes" }); toast("Saved."); refresh(); }),
    (d.payouts || []).length > 0 && rows(d.payouts, (p) => [who(`${credits(p.credits_cents)} credits`, dateTime(p.created_at)), h("span", { className: "tag" }, t(p.status))], "")];
}

async function library(d) {
  const items = await api(`/schools/${d.school.id}/library`);
  const up = form([field("Kind of work", "collection", { options: [["original", "Made by the school"], ["publication", "Book or manuscript by someone else"]] }),
    field("File", "file", { type: "file", required: true }), field("Title", "title", { required: true }), field("Author (when not the school's own)", "author"),
    field("Year", "year", { type: "number", value: new Date().getFullYear(), required: true }), field("Category", "category", { options: state.config.categories }),
    field("Subject", "subject", { required: true }), field("Description", "description", { type: "textarea" }),
    field("Why may it be shared? (for other authors' works)", "rights", { options: [["public_domain", "Public domain"], ["open_licence", "Open licence"], ["permission", "Permission from the rights holder"]] }),
    check("I confirm the school has the right to share this file.", "declare")], "Add to the school library", async (_, el) => {
      const fd = new FormData(el); fd.append("school_id", d.school.id); await api("/library", { form: fd }); toast("Added to the school library."); refresh(); });
  return [h("h2", null, "School library"), h("p", { className: "hint" }, "Free for everyone in the school. People outside pay when you set a price on the school's own work. Books by other authors stay internal and free."),
    rows(items, (i) => [who(i.title, `${i.subject} · ${i.uploader}`, " · ", t(i.rights_class === "original" ? "Made by the school" : "Free: written by someone else"), i.price_cents ? " · " + t("{c} credits", { c: credits(i.price_cents) }) : ""),
      LEAD.includes(d.me.role) && i.rights_class === "original" ? form([field("Price for outsiders in credits (0 for none)", "price", { type: "number", min: 0, step: "0.01", value: i.price_cents / 100 })], "Set price",
        async (v) => { await post(`/schools/${d.school.id}/library/${i.id}/price`, v); toast("Saved."); refresh(); }) : null], "Nothing here yet."),
    d.me.role !== "student" && up];
}

export async function school(id) {
  const d = await api("/schools/" + id);
  d.students = LEAD.concat("clerk").includes(d.me.role) ? await api(`/schools/${id}/students`) : [];
  const live = d.school.status === "certified";
  return h("div", null, h("a", { href: "#/schools" }, "All schools"), h("h1", { translate: false }, d.school.name), h("p", { className: "hint" }, t(ROLES[d.me.role]), " · ", t(STATUS[d.school.status])),
    !live && h("p", { className: "hint" }, d.school.status === "pending" ? "The e-Ducation team is checking your registration. You can use the school as soon as it is certified."
      : (d.school.decision_note || "This school cannot be used right now.")),
    live && d.me.role === "student" && h("p", null, h("a", { href: `#/report/${id}/${d.me.id}` }, "My report card"), " · ", h("a", { href: `#/transcript/${id}/${d.me.id}` }, "My transcript")),
    live && [overview(d), manage(d), reportLinks(d, d.students), await termsSection(d), money(d), await library(d)], d.school.status !== "pending" && await planCard(d), d.me.role !== "student" && [h("h2", null, "Who reports to whom"), chart(d)],
    h("p", null, act("Leave this school", () => post(`/schools/${id}/members/${d.me.id}/end`), "You left the school.", "plain")));
}
