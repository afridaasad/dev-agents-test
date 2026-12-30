/* Which page is shown, and who is signed in. */
import { api } from "./api.js";
import { clearCompanies, onSubmit, showErrors } from "./forms.js";

const byId = (id) => document.getElementById(id);
const signedOutPages = { signin: "Sign in", signup: "Create a company account" };
const signedInPages = { dashboard: "Dashboard" };
const roles = { admin: "Admin", reviewer: "Reviewer", vendor: "Vendor" };
let user = null;
let ready = false;

function showPageError(message, canRetry) {
  byId("page-error-text").textContent = message;
  byId("retry-button").hidden = !canRetry;
  byId("page-error").hidden = !message;
}

function setMenu(open) {
  byId("menu").classList.toggle("open", open);
  byId("menu-button").setAttribute("aria-expanded", String(open));
}

/* Shows the page named after "#/", or the right one for someone signed in or out. */
function route(moveFocus) {
  if (!ready) return;
  const pages = user ? signedInPages : signedOutPages;
  let name = location.hash.replace("#/", "");
  if (!Object.hasOwn(pages, name)) {
    name = Object.keys(pages)[0];
    history.replaceState(null, "", "#/" + name);
  }
  document.querySelectorAll("section[id^=view-]").forEach((view) => {
    view.hidden = view.id !== "view-" + name;
  });
  byId("sidebar").hidden = !user;
  if (user) {
    byId("account-name").textContent = user.name;
    byId("account-detail").textContent = roles[user.role] + ", " + user.company.name;
  }
  document.querySelectorAll("[data-nav]").forEach((link) => {
    if (link.dataset.nav === name) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  setMenu(false);
  document.title = pages[name] + " · Vendor Onboarding";
  if (moveFocus) byId("view-" + name).querySelector("h1").focus();
}

/* After signing in or out: forget what was typed and go to the first page. */
function changeUser(next, notice) {
  user = next;
  for (const form of document.forms) {
    form.reset();
    showErrors(form, "");
    clearCompanies(form);
  }
  showPageError("");
  byId("notice").textContent = notice;
  history.replaceState(null, "", user ? "#/dashboard" : "#/signin");
  route(true);
}

async function start() {
  showPageError("");
  byId("loading").hidden = false;
  try {
    user = await api("auth/me");
    ready = true;
  } catch (error) {
    if (error.status === 401) {
      ready = true;
    } else {
      showPageError(error.message, true);
    }
  }
  byId("loading").hidden = true;
  route(false);
}

onSubmit(byId("signin-form"), async (details) => {
  const fields = {};
  if (!details.email.trim()) fields.email = "Enter your email address.";
  if (!details.password) fields.password = "Enter your password.";
  if (Object.keys(fields).length) {
    showErrors(byId("signin-form"), "Check the marked fields and try again.", fields);
    return;
  }
  if (details.company_id) details.company_id = Number(details.company_id);
  const person = await api("auth/signin", details);
  changeUser(person, "You are signed in.");
});

onSubmit(byId("signup-form"), async (details) => {
  const person = await api("auth/signup", details);
  changeUser(person, "Your company account is ready.");
});

/* A different email or password may belong to different companies. */
["signin-email", "signin-password"].forEach((id) => {
  byId(id).addEventListener("input", () => clearCompanies(byId("signin-form")));
});

byId("signout-button").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await api("auth/signout", {});
    changeUser(null, "You have signed out.");
  } catch (error) {
    showPageError(error.message, false);
  } finally {
    button.disabled = false;
  }
});

byId("menu-button").addEventListener("click", () => setMenu(!byId("menu").classList.contains("open")));
byId("retry-button").addEventListener("click", start);
byId("skip").addEventListener("click", (event) => {
  event.preventDefault();
  byId("main").focus();
});
window.addEventListener("hashchange", () => {
  byId("notice").textContent = "";
  showPageError("");
  route(true);
});

start();
