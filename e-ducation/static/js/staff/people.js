import { api, post } from "../api.js";
import { dateTime } from "../state.js";
import { act, field, form, h, refresh, rows, table, toast, who } from "../ui.js";

export async function people(me) {
  const list = await api("/staff/people");
  const manage = me.department === "management";
  return h("div", null, h("h1", null, "Staff"),
    manage && h("details", null, h("summary", null, "Add a staff member"), form([
      field("Name", "name", { required: true }), field("Work email", "email", { type: "email", required: true }),
      field("Department", "department", { options: [["support", "Customer service"], ["tech", "Tech"], ["management", "Management"]] }),
      field("Temporary password", "password", { type: "password", required: true, minLength: 10, hint: "They will set up two-step sign-in at first login." })], "Add staff member", async (d) => { await post("/staff/people", d); toast("Staff member added."); refresh(); })),
    rows(list, (s) => [who(`${s.name} (${s.department})`, `${s.email}. Two-step ${s.totp_on ? "on" : "not yet set up"}. Added ${dateTime(s.created_at)}.`),
      manage && s.id !== me.id ? h("div", { className: "actions" },
        act(s.active ? "Deactivate" : "Reactivate", () => post(`/staff/people/${s.id}/active`, { active: !s.active }), "Done.", s.active ? "plain" : ""),
        act("Reset two-step", () => post(`/staff/people/${s.id}/reset-2fa`), "Reset. They set it up again at next sign-in.", "plain")) : (s.active ? "" : h("span", { className: "tag" }, "Inactive"))], "No staff yet."));
}

export async function audit() {
  const list = await api("/staff/audit");
  return h("div", null, h("h1", null, "Audit trail"), h("p", { className: "hint" }, "Every change and every look at a user's account is recorded here. The newest 200 entries."),
    table(["When", "Who", "What", "About", "Detail"], list.map((a) => [dateTime(a.created_at), a.actor, a.action.replaceAll("_", " "), a.target, a.detail])));
}
