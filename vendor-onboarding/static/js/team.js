/* The Team page: the company's logins and their password links. */
import { api } from "./api.js";
import { onSubmit } from "./forms.js";

const byId = (id) => document.getElementById(id);
const roleNames = { admin: "Admin", reviewer: "Reviewer" };
let app; // what main.js lets this page do: currentUser, refreshUser, signedOut, notify
let latest = 0; // only the newest load may draw the list

function element(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(...children);
  return node;
}

export function clearTeam() {
  latest += 1;
  byId("team-list").replaceChildren();
  byId("link-box").hidden = true;
  byId("link-url").value = "";
  byId("copy-result").textContent = "";
  byId("team-loading").hidden = true;
  byId("team-error").hidden = true;
  byId("team-empty").hidden = true;
}

function showError(message) {
  byId("team-error-text").textContent = message;
  byId("team-error").hidden = !message;
}

/* A sign-in that ended or a role that changed is handled by leaving the page. */
async function handled(error) {
  if (error.status === 401) app.signedOut("Please sign in to continue.");
  else if (error.status === 403) await app.refreshUser();
  else return false;
  return true;
}

export async function loadTeam() {
  const load = ++latest;
  showError("");
  byId("team-loading").hidden = false;
  try {
    const { users } = await api("team");
    if (load !== latest) return;
    byId("team-list").replaceChildren(...users.map(row));
    byId("team-empty").hidden = users.length > 1;
  } catch (error) {
    if (load !== latest || (await handled(error))) return;
    byId("team-list").replaceChildren();
    showError(error.message);
  }
  byId("team-loading").hidden = true;
}

function showLink(link, person) {
  byId("link-url").value = new URL(link, location.href).href;
  byId("link-help").textContent = "Send this link to " + person.name + " (" + person.email
    + "). No email is sent. It works once, for 24 hours, and replaces any earlier link.";
  byId("copy-result").textContent = "";
  byId("link-box").hidden = false;
  byId("link-url").focus();
  byId("link-url").select();
}

/* One change to one person, with its button locked until the answer is back. */
async function act(button, change) {
  button.disabled = true;
  showError("");
  app.notify("");
  try {
    await change();
  } catch (error) {
    if (!(await handled(error))) {
      showError(error.message);
      byId("team-error").scrollIntoView({ block: "nearest" });
    }
  } finally {
    button.disabled = false;
  }
}

async function afterChange(message, isSelf) {
  app.notify(message);
  byId("link-box").hidden = true;
  if (isSelf) await app.refreshUser();
  if (app.currentUser()?.role !== "admin") {
    document.querySelector("main section:not([hidden]) h1")?.focus();
    return;
  }
  await loadTeam();
  document.querySelector("#view-team h1").focus();
}

function row(person) {
  const isSelf = person.email === app.currentUser().email;
  const select = element("select", { id: "role-" + person.id },
    ...Object.entries(roleNames).map(([value, text]) => element("option", { value }, text)));
  select.value = person.role;

  const button = (text, style, action) => {
    const node = element("button", { type: "button", className: "button " + style }, text);
    node.setAttribute("aria-label", text + " for " + person.name);
    node.addEventListener("click", () => act(node, action));
    return node;
  };

  const save = button("Save role", "secondary", async () => {
    if (isSelf && select.value !== "admin" && person.role === "admin"
        && !window.confirm("Make yourself a Reviewer? You will no longer be able to manage logins.")) return;
    await api(`team/${person.id}/role`, { role: select.value });
    await afterChange(person.name + " is now " + (select.value === "admin" ? "an Admin." : "a Reviewer."), isSelf);
  });
  const reset = button("Reset password link", "secondary", async () => {
    const { link } = await api(`team/${person.id}/reset-link`, {});
    showLink(link, person);
    app.notify("The password link for " + person.name + " is ready.");
  });
  const remove = button("Remove", "danger", async () => {
    const question = "Remove " + person.name + " (" + person.email + ") from the team? They will be signed out.";
    if (!window.confirm(question)) return;
    await api(`team/${person.id}/remove`, {});
    if (isSelf) app.signedOut("You have removed your own login.");
    else await afterChange(person.name + " has been removed.", false);
  });

  return element("li", { className: "card" },
    element("p", { className: "person" },
      element("strong", {}, person.name + (isSelf ? " (you)" : "")), " " + person.email + " ",
      element("span", { className: "label" }, roleNames[person.role]), " ",
      ...(person.has_password ? [] : [element("span", { className: "label waiting" }, "Password not set yet")])),
    element("div", { className: "actions" },
      element("label", { htmlFor: select.id }, "Role"), select, save, reset, remove));
}

export function setUpTeam(handlers) {
  app = handlers;
  const form = byId("team-form");
  onSubmit(form, async (details) => {
    app.notify("");
    try {
      const { user, link } = await api("team", details);
      form.reset();
      app.notify(user.name + " has been added. Send them the link so they can set a password.");
      await loadTeam();
      showLink(link, user);
    } catch (error) {
      if (!(await handled(error))) throw error;
    }
  });
  byId("team-retry").addEventListener("click", loadTeam);
  byId("copy-button").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(byId("link-url").value);
      byId("copy-result").textContent = "Link copied.";
    } catch (error) {
      // Browsers only allow copying on https or localhost.
      console.warn(error);
      byId("link-url").select();
      byId("copy-result").textContent = "Could not copy. The link is selected, so copy it yourself.";
    }
  });
}
