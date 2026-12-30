/* Which page is shown, and who is signed in. */
import { api } from "./api.js";
import { clearDashboard, loadDashboard, setUpDashboard } from "./dashboard.js";
import { clearCompanies, onSubmit, showErrors } from "./forms.js";
import { INVITE, clearInvite, loadInvite, setUpInvite } from "./invite.js";
import { clearPortal, loadPortal, setUpPortal } from "./portal.js";
import { clearReview, loadReview, setUpReview } from "./review.js";
import { clearTeam, loadTeam, setUpTeam } from "./team.js";
import { chooseFilters, clearVendor, clearVendorList, loadVendor, loadVendorList, setUpVendors } from "./vendors.js";

const byId = (id) => document.getElementById(id);
const signedOutPages = { signin: "Sign in", signup: "Create a company account" };
const reviewerPages = { dashboard: "Dashboard", vendors: "Vendors", review: "Review queue" };
const adminPages = { dashboard: "Dashboard", vendors: "Vendors", review: "Review queue", team: "Team" };
const vendorPages = { portal: "Your company" };
const LINK = "set-password/"; // followed by the token; open to anyone, signed in or not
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
  let pages = signedOutPages;
  if (user) pages = { admin: adminPages, vendor: vendorPages }[user.role] || reviewerPages;
  let [name, query] = location.hash.replace("#/", "").split("?"); // the query narrows the vendor list
  const usingInvite = name.startsWith(INVITE);
  const usingLink = usingInvite || name.startsWith(LINK);
  // One vendor's page, "vendor/<id>", for staff. In the menu it belongs to Vendors, or for a Reviewer the queue.
  const vendorId = user && user.role !== "vendor" ? /^vendor\/(\d+)$/.exec(name)?.[1] : undefined;
  if (usingLink) {
    name = usingInvite ? "invite" : "set-password";
  } else if (vendorId) {
    name = "vendor";
  } else if (!Object.hasOwn(pages, name)) {
    name = Object.keys(pages)[0];
    history.replaceState(null, "", "#/" + name);
  }
  document.querySelectorAll("section[id^=view-]").forEach((view) => {
    view.hidden = view.id !== "view-" + name;
  });
  byId("sidebar").hidden = !user || usingLink;
  document.querySelectorAll("[data-nav]").forEach((link) => {
    link.hidden = !Object.hasOwn(pages, link.dataset.nav);
  });
  if (user) {
    byId("account-name").textContent = user.name;
    byId("account-detail").textContent = roles[user.role] + ", " + user.company.name;
  }
  document.querySelectorAll("[data-nav]").forEach((link) => {
    const section = vendorId ? (user.role === "admin" ? "vendors" : "review") : name;
    if (link.dataset.nav === section) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  setMenu(false);
  let title = pages[name];
  if (usingLink) title = usingInvite ? "Your invite" : "Set your password";
  else if (vendorId) title = "Vendor";
  document.title = title + " · Vendor Onboarding";
  if (moveFocus) byId("view-" + name).querySelector("h1").focus();
  clearDashboard();
  clearTeam();
  clearVendor();
  clearVendorList();
  clearInvite();
  clearPortal();
  clearReview();
  if (usingInvite) loadInvite();
  if (name === "dashboard") loadDashboard();
  if (name === "vendors" && query) chooseFilters(query);
  if (name === "vendors") loadVendorList();
  if (name === "review") loadReview();
  if (name === "portal") loadPortal();
  if (name === "team") loadTeam();
  if (vendorId) loadVendor(vendorId);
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

/* The signed-in person's role changed: read it again and show what they may now see. */
async function refreshUser() {
  try {
    user = await api("auth/me");
  } catch (error) {
    if (error.status === 401) changeUser(null, "Please sign in to continue.");
    else showPageError(error.message, false);
    return;
  }
  route(false);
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

onSubmit(byId("set-password-form"), async (details) => {
  details.token = location.hash.replace("#/" + LINK, "");
  await api("auth/set-password", details);
  changeUser(null, "Your password is saved. Sign in with it.");
});

const pageHandlers = {
  currentUser: () => user,
  refreshUser,
  signedOut: (notice) => changeUser(null, notice),
  notify: (notice) => { byId("notice").textContent = notice; },
  // Unlike following a link, this does not clear a notice set straight afterwards.
  open: (name) => {
    history.replaceState(null, "", "#/" + name);
    route(true);
  },
};
setUpDashboard(pageHandlers);
setUpTeam(pageHandlers);
setUpVendors(pageHandlers);
setUpPortal(pageHandlers);
setUpReview(pageHandlers);
setUpInvite(() => changeUser(null, "Your password is saved. Sign in with your email and new password."));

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
/* "Try again" disappears once pressed, so the focus goes to the page's heading instead of being lost. */
document.querySelectorAll("section button[id$=-retry]").forEach((button) => {
  button.addEventListener("click", () => button.closest("section").querySelector("h1").focus());
});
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
