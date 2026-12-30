/* The Dashboard: how many of each, with every number opening the list it counts. */
import { api } from "./api.js";

const byId = (id) => document.getElementById(id);
let app; // what main.js lets this page do: currentUser, refreshUser, signedOut
let latest = 0; // only the newest load may fill the page

export function clearDashboard() {
  latest += 1;
  for (const id of ["dashboard-loading", "dashboard-error", "dashboard-empty", "dashboard-counts"]) {
    byId(id).hidden = true;
  }
  document.querySelectorAll("[data-count] .number").forEach((number) => { number.textContent = ""; });
}

export async function loadDashboard() {
  clearDashboard();
  const load = latest;
  byId("dashboard-loading").hidden = false;
  try {
    const found = await api("dashboard");
    if (load !== latest) return;
    const counts = { ...found.statuses, waiting_for_review: found.waiting_for_review,
      expiring_soon: found.expiring_soon };
    document.querySelectorAll("[data-count]").forEach((link) => {
      link.querySelector(".number").textContent = counts[link.dataset.count];
    });
    const none = Object.values(found.statuses).every((count) => count === 0);
    const admin = app.currentUser().role === "admin";
    byId("dashboard-empty-next").textContent = admin ? "Add your first vendor on the Vendors page."
      : "They are counted here once an Admin adds them.";
    byId("dashboard-empty-link").hidden = !admin;
    byId("dashboard-empty").hidden = !none;
    byId("dashboard-counts").hidden = none;
  } catch (error) {
    if (load !== latest) return;
    // A sign-in that ended or a role that changed is handled by leaving the page.
    if (error.status === 401) return app.signedOut("Please sign in to continue.");
    if (error.status === 403) return app.refreshUser();
    byId("dashboard-error-text").textContent = error.message;
    byId("dashboard-error").hidden = false;
  }
  byId("dashboard-loading").hidden = true;
}

export function setUpDashboard(handlers) {
  app = handlers;
  byId("dashboard-retry").addEventListener("click", loadDashboard);
}
