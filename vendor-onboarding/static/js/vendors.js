/* The list of vendors, adding one, and the page of one vendor: what is known about them, editing and removing. */
import { api, download } from "./api.js";
import { onSubmit, showErrors } from "./forms.js";
import { decisionLabel } from "./portal.js";
import { handled } from "./shared.js";

const byId = (id) => document.getElementById(id);
const KINDS = { insurance: "Insurance certificate", w9: "W-9", safety: "Signed safety form" };
let app; // what main.js lets these pages do: currentUser, refreshUser, signedOut, notify, open
let shownId = null; // the vendor whose page is open
let savedName = ""; // its company name as saved, not as being typed
let latest = 0; // only the newest load may fill the page
let listLatest = 0; // the same for the list
let filters = {}; // the search and filters last asked for, not ones still being chosen
let page = 1;

const statusClass = (status) => "label status-" + status.toLowerCase().replaceAll(" ", "-");

export function clearVendorList() {
  listLatest += 1;
  byId("vendor-list").replaceChildren();
  byId("vendor-count").textContent = "";
  for (const id of ["vendor-list-loading", "vendor-list-error", "vendor-list-empty", "vendor-pages",
    "vendor-export-error"]) {
    byId(id).hidden = true;
  }
}

function row(vendor) {
  const item = document.createElement("li");
  const link = document.createElement("a");
  link.href = "#/vendor/" + vendor.id;
  link.textContent = vendor.company_name;
  const status = document.createElement("span");
  status.className = statusClass(vendor.status);
  status.textContent = vendor.status;
  const contact = document.createElement("p");
  contact.textContent = [vendor.contact_name, vendor.email, vendor.phone].join(" · ");
  const work = document.createElement("p");
  work.className = "hint";
  const others = vendor.trades.filter((trade) => trade !== vendor.trade);
  work.textContent = "Trade: " + vendor.trade + (others.length ? ` (also ${others.join(", ")})` : "")
    + (vendor.expires_on ? " · Insurance expiry date: " + vendor.expires_on : "");
  item.append(link, " ", status, contact, work);
  return item;
}

export async function loadVendorList() {
  clearVendorList();
  const load = listLatest;
  const admin = app.currentUser().role === "admin";
  byId("vendor-add").hidden = !admin;
  byId("vendor-add-jump").hidden = !admin;
  byId("vendor-list-loading").hidden = false;
  try {
    const found = await api("vendors?" + new URLSearchParams({ ...filters, page }));
    if (load !== listLatest) return;
    // The page asked for no longer exists, for example after a removal: show the last one.
    if (page > found.pages) {
      page = found.pages;
      await loadVendorList();
      return;
    }
    byId("vendor-list").replaceChildren(...found.vendors.map(row));
    byId("vendor-count").textContent = found.total
      ? `${found.total} ${found.total === 1 ? "vendor" : "vendors"}` : "";
    const narrowed = ["search", "status", "trade", "expiring"].some((name) => filters[name]?.trim());
    let empty = "No vendors match. Change the search or filters, or press Clear.";
    if (!narrowed) {
      empty = admin ? "No vendors yet. Press Add a vendor to add the first one."
        : "No vendors yet. They appear here once an Admin adds them.";
    }
    byId("vendor-list-empty").textContent = empty;
    byId("vendor-list-empty").hidden = found.total > 0;
    byId("vendor-page-info").textContent = `Page ${found.page} of ${found.pages}`;
    byId("vendor-previous").disabled = found.page <= 1;
    byId("vendor-next").disabled = found.page >= found.pages;
    byId("vendor-pages").hidden = found.pages <= 1;
  } catch (error) {
    if (load !== listLatest || (await handled(app, error))) return;
    byId("vendor-list-error-text").textContent = error.message;
    byId("vendor-list-error").hidden = false;
  }
  byId("vendor-list-loading").hidden = true;
}

/* A link such as "#/vendors?status=Approved" replaces whatever was searched or filtered before. */
export function chooseFilters(query) {
  const form = byId("vendor-filters");
  form.reset();
  for (const [name, value] of new URLSearchParams(query)) {
    const control = form.elements.namedItem(name);
    if (control) control.value = value;
  }
  filters = Object.fromEntries(new FormData(form));
}

/* Previous and Next: the focus goes to the top of the list, where the new page starts. */
function turnPage(step) {
  page += step;
  byId("vendor-list-title").focus();
  loadVendorList();
}

/* Saves every vendor that fits the search and filters of the list on screen, not only the page shown. */
async function exportList(event) {
  const button = event.currentTarget;
  const user = app.currentUser();
  button.disabled = true;
  byId("vendor-export-error").hidden = true;
  app.notify("");
  try {
    const file = await download("vendors/export.csv?" + new URLSearchParams(filters));
    if (app.currentUser() !== user) return; // signed out while waiting
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = "vendors.csv";
    link.click();
    // Not at once: some browsers are still reading the file.
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    app.notify("The CSV file is ready. Look for vendors.csv in your downloads.");
  } catch (error) {
    if (app.currentUser() !== user || (await handled(app, error))) return;
    byId("vendor-export-error").textContent = error.message;
    byId("vendor-export-error").hidden = false;
  } finally {
    button.disabled = false;
  }
}

export function clearVendor() {
  latest += 1;
  shownId = null;
  byId("vendor-added").hidden = true;
  byId("vendor-details").hidden = true;
  byId("vendor-loading").hidden = true;
  byId("vendor-error").hidden = true;
  byId("vendor-edit-form").reset();
  showErrors(byId("vendor-edit-form"), "");
  for (const kind of ["invite", "reset"]) {
    byId(kind + "-box").hidden = true;
    byId(kind + "-url").value = "";
    byId(kind + "-copy-result").textContent = "";
  }
  for (const id of ["vendor-profile", "vendor-documents", "vendor-history"]) byId(id).replaceChildren();
}

function showError(message) {
  byId("vendor-error-text").textContent = message;
  byId("vendor-error").hidden = !message;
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
  byId("vendor-status").className = statusClass(vendor.status);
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
  byId("vendor-reset-card").hidden = vendor.email_editable; // nothing to reset before there is a password
}

/* After a change made here: read the record again so the profile and history include it. */
async function refresh(load) {
  try {
    const record = await api(`vendors/${shownId}`);
    if (load === latest) show(record);
  } catch (error) {
    if (load !== latest || (await handled(app, error))) return;
    showError(error.message);
  }
}

export async function loadVendor(id) {
  const load = ++latest;
  shownId = id;
  // A Reviewer only looks: they cannot change anything.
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
    if (load !== latest || (await handled(app, error))) return;
    showError(error.message);
  }
  byId("vendor-loading").hidden = true;
}

/* A button that makes a one-time link, and the box that shows it for copying. */
function setUpLink(kind, address, name) {
  const url = byId(kind + "-url");
  const result = byId(kind + "-copy-result");

  byId("vendor-" + kind).addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    showError("");
    app.notify("");
    const load = latest;
    try {
      const { link } = await api(address(shownId), {});
      if (load !== latest) return;
      url.value = new URL(link, location.href).href;
      result.textContent = "";
      byId(kind + "-box").hidden = false;
      url.focus();
      url.select();
      app.notify(`The ${name} for ${savedName} is ready.`);
      await refresh(load);
    } catch (error) {
      if (load !== latest || (await handled(app, error))) return;
      showError(error.message);
      byId("vendor-error").scrollIntoView({ block: "nearest" });
    } finally {
      button.disabled = false;
    }
  });

  byId(kind + "-copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(url.value);
      result.textContent = "Link copied.";
    } catch (error) {
      // Browsers only allow copying on https or localhost.
      console.warn(error);
      url.select();
      result.textContent = "Could not copy. The link is selected, so copy it yourself.";
    }
  });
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
      await loadVendorList();
    } catch (error) {
      if (!(await handled(app, error))) throw error;
    }
  });

  const filterForm = byId("vendor-filters");
  onSubmit(filterForm, async (chosen) => {
    filters = chosen;
    page = 1;
    history.replaceState(null, "", "#/vendors"); // so a reload does not bring back the filters of a link
    await loadVendorList();
  });
  // Also happens when someone signs in or out, so the next person starts with the whole list.
  filterForm.addEventListener("reset", () => {
    filters = {};
    page = 1;
  });
  byId("filter-clear").addEventListener("click", () => {
    filterForm.reset();
    history.replaceState(null, "", "#/vendors");
    loadVendorList();
  });
  byId("vendor-export").addEventListener("click", exportList);
  byId("vendor-previous").addEventListener("click", () => turnPage(-1));
  byId("vendor-next").addEventListener("click", () => turnPage(1));
  byId("vendor-list-retry").addEventListener("click", loadVendorList);
  byId("vendor-add-jump").addEventListener("click", () => byId("vendor-company").focus());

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
      if (!(await handled(app, error))) throw error;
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
      if (!(await handled(app, error))) {
        showError(error.message);
        byId("vendor-error").scrollIntoView({ block: "nearest" });
      }
    } finally {
      button.disabled = false;
    }
  });

  setUpLink("invite", (id) => `vendors/${id}/invite-link`, "invite link");
  setUpLink("reset", (id) => `vendors/${id}/reset-link`, "password reset link");

  byId("vendor-retry").addEventListener("click", () => loadVendor(shownId));
}
