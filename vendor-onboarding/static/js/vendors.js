/* Adding a vendor, and the page of one vendor: editing and removing. */
import { api } from "./api.js";
import { onSubmit, showErrors } from "./forms.js";

const byId = (id) => document.getElementById(id);
let app; // what main.js lets these pages do: refreshUser, signedOut, notify, open
let shownId = null; // the vendor whose page is open
let savedName = ""; // its company name as saved, not as being typed
let latest = 0; // only the newest load may fill the page

export function clearVendor() {
  latest += 1;
  shownId = null;
  byId("vendor-added").hidden = true;
  byId("vendor-details").hidden = true;
  byId("vendor-loading").hidden = true;
  byId("vendor-error").hidden = true;
  byId("vendor-edit-form").reset();
  showErrors(byId("vendor-edit-form"), "");
}

function showError(message) {
  byId("vendor-error-text").textContent = message;
  byId("vendor-error").hidden = !message;
}

/* A sign-in that ended or a role that changed is handled by leaving the page. */
async function handled(error) {
  if (error.status === 401) app.signedOut("Please sign in to continue.");
  else if (error.status === 403) await app.refreshUser();
  else return false;
  return true;
}

function fill(vendor) {
  savedName = vendor.company_name;
  const fields = byId("vendor-edit-form").elements;
  for (const name of ["company_name", "contact_name", "email", "phone", "trade"]) {
    fields[name].value = vendor[name];
  }
}

export async function loadVendor(id) {
  const load = ++latest;
  shownId = id;
  showError("");
  byId("vendor-loading").hidden = false;
  try {
    const { vendor } = await api(`vendors/${id}`);
    if (load !== latest) return;
    fill(vendor);
    byId("vendor-edit-email").readOnly = !vendor.email_editable;
    byId("vendor-edit-email-hint").textContent = vendor.email_editable ? ""
      : "The vendor signs in with this email, so it cannot be changed.";
    byId("vendor-details").hidden = false;
  } catch (error) {
    if (load !== latest || (await handled(error))) return;
    showError(error.message);
  }
  byId("vendor-loading").hidden = true;
}

export function setUpVendors(handlers) {
  app = handlers;

  const addForm = byId("vendor-form");
  onSubmit(addForm, async (details) => {
    app.notify("");
    byId("vendor-added").hidden = true;
    try {
      const { vendor } = await api("vendors", details);
      addForm.reset();
      app.notify(vendor.company_name + " has been added.");
      byId("vendor-added-link").href = "#/vendor/" + vendor.id;
      byId("vendor-added-link").textContent = "Edit or remove " + vendor.company_name;
      byId("vendor-added").hidden = false;
      document.querySelector("#view-vendors h1").focus(); // brings the confirmation into view
    } catch (error) {
      if (!(await handled(error))) throw error;
    }
  });

  const editForm = byId("vendor-edit-form");
  onSubmit(editForm, async (details) => {
    app.notify("");
    const load = latest;
    try {
      const { vendor } = await api(`vendors/${shownId}`, details);
      if (load !== latest) return;
      fill(vendor);
      app.notify("Changes to " + vendor.company_name + " have been saved.");
      document.querySelector("#view-vendor h1").focus();
    } catch (error) {
      if (!(await handled(error))) throw error;
    }
  });

  byId("vendor-remove").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    const name = savedName;
    if (!window.confirm("Remove " + name + "? They will no longer be able to sign in.")) return;
    button.disabled = true;
    showError("");
    app.notify("");
    const load = latest;
    try {
      await api(`vendors/${shownId}/remove`, {});
      if (load === latest) app.open("vendors");
      app.notify(name + " has been removed.");
    } catch (error) {
      if (!(await handled(error))) {
        showError(error.message);
        byId("vendor-error").scrollIntoView({ block: "nearest" });
      }
    } finally {
      button.disabled = false;
    }
  });

  byId("vendor-retry").addEventListener("click", () => loadVendor(shownId));
}
