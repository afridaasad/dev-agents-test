/* Adding a vendor, and the page of one vendor: what is known about them, editing and removing. */
import { api } from "./api.js";
import { onSubmit, showErrors } from "./forms.js";
import { decisionLabel } from "./portal.js";

const byId = (id) => document.getElementById(id);
const KINDS = { insurance: "Insurance certificate", w9: "W-9", safety: "Signed safety form" };
let app; // what main.js lets these pages do: currentUser, refreshUser, signedOut, notify, open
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
  byId("invite-box").hidden = true;
  byId("invite-url").value = "";
  byId("invite-copy-result").textContent = "";
  for (const id of ["vendor-profile", "vendor-documents", "vendor-history"]) byId(id).replaceChildren();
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

function showProfile(vendor) {
  const known = [["Company name", vendor.company_name], ["Contact name", vendor.contact_name],
    ["Email", vendor.email], ["Phone", vendor.phone], ["Main trade", vendor.trade],
    ["Address", vendor.address], ["Tax ID", vendor.tax_id], ["Trades", vendor.trades.join(", ")]];
  byId("vendor-profile").replaceChildren(...known.flatMap(([name, value]) => {
    const term = document.createElement("dt");
    term.textContent = name;
    const detail = document.createElement("dd");
    detail.textContent = value || "Not filled in yet";
    if (name === "Address") detail.className = "lines";
    return [term, detail];
  }));
}

/* Every version, newest first. The first one seen of each kind is its current version. */
function showDocuments(documents) {
  const seen = new Set();
  byId("vendor-documents-empty").hidden = documents.length > 0;
  byId("vendor-documents").replaceChildren(...documents.map((version) => {
    const current = !seen.has(version.kind);
    seen.add(version.kind);
    const item = document.createElement("li");
    const which = document.createElement("span");
    which.className = "label";
    which.textContent = current ? "Current version" : "Earlier version";
    const link = document.createElement("a");
    link.href = `api/documents/${version.id}/file`;
    link.textContent = version.file_name;
    let detail = ", uploaded " + new Date(version.uploaded_at).toLocaleString();
    if (version.expires_on) detail += ", expires " + version.expires_on;
    item.append(KINDS[version.kind] + ": ", link, detail, " ", which);
    // An earlier version that nobody decided is not waiting for anything.
    if (version.decision || current) item.append(" ", decisionLabel(version));
    if (version.reason) {
      const reason = document.createElement("p");
      reason.className = "reason";
      reason.textContent = "Reason: " + version.reason;
      item.append(reason);
    }
    return item;
  }));
}

function showHistory(entries) {
  byId("vendor-history-empty").hidden = entries.length > 0;
  byId("vendor-history").replaceChildren(...entries.map((entry) => {
    const item = document.createElement("li");
    item.textContent = `${new Date(entry.at).toLocaleString()}: ${entry.who}, ${entry.what}`;
    return item;
  }));
}

/* Everything on the page except the edit form, so that reloading it does not undo what is being typed. */
function show(record) {
  const { vendor } = record;
  byId("vendor-status").textContent = vendor.status;
  byId("vendor-status").className = "label status-" + vendor.status.toLowerCase().replaceAll(" ", "-");
  showProfile(vendor);
  showDocuments(record.documents);
  showHistory(record.history);
  byId("vendor-edit-email").readOnly = !vendor.email_editable;
  byId("vendor-edit-email-hint").textContent = vendor.email_editable ? ""
    : "The vendor signs in with this email, so it cannot be changed.";
  // The email is editable exactly while the vendor has no password, which is when they can be invited.
  byId("vendor-invite").hidden = !vendor.email_editable;
  byId("invite-help").textContent = vendor.email_editable
    ? "The vendor opens the link to set a password. A new link replaces any earlier one."
    : "The vendor has set a password, so no invite is needed.";
}

/* After a change made here: read the record again so the profile and history include it. */
async function refresh(load) {
  try {
    const record = await api(`vendors/${shownId}`);
    if (load === latest) show(record);
  } catch (error) {
    if (load !== latest || (await handled(error))) return;
    showError(error.message);
  }
}

export async function loadVendor(id) {
  const load = ++latest;
  shownId = id;
  // A Reviewer only looks: they have no Vendors page and cannot change anything.
  const admin = app.currentUser().role === "admin";
  byId("vendor-admin").hidden = !admin;
  byId("vendor-back").href = admin ? "#/vendors" : "#/review";
  byId("vendor-back").textContent = admin ? "Back to Vendors" : "Back to Review queue";
  showError("");
  byId("vendor-loading").hidden = false;
  try {
    const record = await api(`vendors/${id}`);
    if (load !== latest) return;
    fill(record.vendor);
    show(record);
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
      await refresh(load);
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

  byId("vendor-invite").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    showError("");
    app.notify("");
    const load = latest;
    try {
      const { link } = await api(`vendors/${shownId}/invite-link`, {});
      if (load !== latest) return;
      byId("invite-url").value = new URL(link, location.href).href;
      byId("invite-copy-result").textContent = "";
      byId("invite-box").hidden = false;
      byId("invite-url").focus();
      byId("invite-url").select();
      app.notify("The invite link for " + savedName + " is ready.");
      await refresh(load);
    } catch (error) {
      if (load !== latest || (await handled(error))) return;
      showError(error.message);
      byId("vendor-error").scrollIntoView({ block: "nearest" });
    } finally {
      button.disabled = false;
    }
  });

  byId("invite-copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(byId("invite-url").value);
      byId("invite-copy-result").textContent = "Link copied.";
    } catch (error) {
      // Browsers only allow copying on https or localhost.
      console.warn(error);
      byId("invite-url").select();
      byId("invite-copy-result").textContent = "Could not copy. The link is selected, so copy it yourself.";
    }
  });

  byId("vendor-retry").addEventListener("click", () => loadVendor(shownId));
}
