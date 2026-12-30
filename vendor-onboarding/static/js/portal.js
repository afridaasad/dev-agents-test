/* The vendor's own page: their company's details, which can be saved in parts, and their documents. */
import { api } from "./api.js";
import { onSubmit, showErrors } from "./forms.js";

const byId = (id) => document.getElementById(id);
let app; // what main.js lets this page do: refreshUser, signedOut, notify
let latest = 0; // only the newest load may fill the page
let documents = []; // every version, newest first
const KINDS = { insurance: "insurance certificate", w9: "W-9", safety: "signed safety form" };
const LIMIT = 10 * 1024 * 1024;

/* The coloured label saying where one version stands. */
export function decisionLabel(version) {
  const [text, style] = {
    approved: ["Approved", "status-approved"],
    rejected: ["Rejected", "status-changes-needed"],
  }[version.decision] || ["Waiting for review", "status-waiting-for-review"];
  const label = document.createElement("span");
  label.className = "label " + style;
  label.textContent = text;
  return label;
}

function showDocuments() {
  for (const kind of Object.keys(KINDS)) {
    const versions = documents.filter((version) => version.kind === kind);
    byId("empty-" + kind).hidden = versions.length > 0;
    byId("versions-" + kind).replaceChildren(...versions.map((version, index) => {
      const item = document.createElement("li");
      const label = document.createElement("span");
      label.className = "label";
      label.textContent = index ? "Earlier version" : "Current version";
      const link = document.createElement("a");
      link.href = `api/documents/${version.id}/file`;
      link.textContent = version.file_name;
      let detail = ", uploaded " + new Date(version.uploaded_at).toLocaleString();
      if (version.expires_on) detail += ", expires " + version.expires_on;
      item.append(label, " ", link, detail);
      // An earlier version that nobody decided is not waiting for anything.
      if (version.decision || !index) item.append(" ", decisionLabel(version));
      if (version.reason) {
        const reason = document.createElement("p");
        reason.className = "reason";
        reason.textContent = "Reason: " + version.reason;
        item.append(reason);
      }
      return item;
    }));
  }
}

export function clearPortal() {
  latest += 1;
  byId("portal-details").hidden = true;
  byId("portal-loading").hidden = true;
  byId("portal-error").hidden = true;
  byId("profile-form").reset();
  showErrors(byId("profile-form"), "");
  byId("portal-intro").textContent = "";
  byId("portal-known").replaceChildren();
  for (const kind of Object.keys(KINDS)) {
    byId("upload-" + kind).reset();
    showErrors(byId("upload-" + kind), "");
  }
  documents = [];
  showDocuments();
}

/* A sign-in that ended or a role that changed is handled by leaving the page. */
async function handled(error) {
  if (error.status === 401) app.signedOut("Please sign in to continue.");
  else if (error.status === 403) await app.refreshUser();
  else return false;
  return true;
}

function fill(profile) {
  byId("portal-intro").textContent = profile.company + " has these details for you. Ask them to correct any mistake.";
  const known = [["Company name", profile.company_name], ["Contact name", profile.contact_name],
    ["Email", profile.email], ["Phone", profile.phone], ["Main trade", profile.trade]];
  byId("portal-known").replaceChildren(...known.flatMap(([name, value]) => {
    const term = document.createElement("dt");
    term.textContent = name;
    const detail = document.createElement("dd");
    detail.textContent = value;
    return [term, detail];
  }));
  const form = byId("profile-form");
  form.elements.address.value = profile.address;
  form.elements.tax_id.value = profile.tax_id;
  form.querySelectorAll("input[name=trades]").forEach((box) => {
    box.checked = profile.trades.includes(box.value);
  });
}

export async function loadPortal() {
  const load = ++latest;
  byId("portal-error").hidden = true;
  byId("portal-loading").hidden = false;
  try {
    const { profile } = await api("portal/profile");
    const uploads = await api("portal/documents");
    if (load !== latest) return;
    fill(profile);
    documents = uploads.documents;
    showDocuments();
    byId("portal-details").hidden = false;
  } catch (error) {
    if (load !== latest || (await handled(error))) return;
    byId("portal-error-text").textContent = error.message;
    byId("portal-error").hidden = false;
  }
  byId("portal-loading").hidden = true;
}

function setUpUpload(kind) {
  const form = byId("upload-" + kind);
  onSubmit(form, async () => {
    app.notify("");
    const file = form.elements.file.files[0];
    const fields = {};
    if (!file) fields.file = "Choose a file to upload.";
    else if (file.size > LIMIT) fields.file = "This file is larger than 10 MB. Choose a smaller one.";
    if (kind === "insurance" && !form.elements.expires_on.value) {
      fields.expires_on = "Enter the date the certificate expires.";
    }
    if (Object.keys(fields).length) {
      showErrors(form, "Check the marked fields and try again.", fields);
      return;
    }
    const load = latest;
    const button = form.querySelector("button[type=submit]");
    button.textContent = "Uploading…";
    try {
      const { document: version } = await api("portal/documents/" + kind, new FormData(form));
      if (load !== latest) return;
      documents.unshift(version);
      showDocuments();
      form.reset();
      app.notify(`Your ${KINDS[kind]} has been uploaded.`);
      document.querySelector("#view-portal h1").focus();
    } catch (error) {
      if (!(await handled(error))) throw error;
    } finally {
      button.textContent = "Upload";
    }
  });
}

export function setUpPortal(handlers) {
  app = handlers;
  const form = byId("profile-form");
  onSubmit(form, async (details) => {
    app.notify("");
    const load = latest;
    details.trades = new FormData(form).getAll("trades"); // every ticked box, not only the last
    try {
      const { profile } = await api("portal/profile", details);
      if (load !== latest) return;
      fill(profile);
      app.notify("Your details have been saved.");
      document.querySelector("#view-portal h1").focus(); // brings the confirmation into view
    } catch (error) {
      if (!(await handled(error))) throw error;
    }
  });
  for (const kind of Object.keys(KINDS)) setUpUpload(kind);
  byId("portal-retry").addEventListener("click", loadPortal);
}
