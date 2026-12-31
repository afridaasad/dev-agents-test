/* The vendor's own page: their company's details, which can be saved in parts, and their documents. */
import { api } from "./api.js";
import { onSubmit, showErrors } from "./forms.js";
import { KINDS, handled, versionItem } from "./shared.js";

const byId = (id) => document.getElementById(id);
let app; // what main.js lets this page do: refreshUser, signedOut, notify
let latest = 0; // only the newest load may fill the page
let documents = []; // every version, newest first
const LIMIT = 10 * 1024 * 1024;

function showDocuments() {
  for (const kind of Object.keys(KINDS)) {
    const versions = documents.filter((version) => version.kind === kind);
    byId("empty-" + kind).hidden = versions.length > 0;
    byId("versions-" + kind).replaceChildren(...versions.map((version, index) => versionItem(version, index === 0)));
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
    if (load !== latest || (await handled(app, error))) return;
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
      if (!(await handled(app, error))) throw error;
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
      if (!(await handled(app, error))) throw error;
    }
  });
  for (const kind of Object.keys(KINDS)) setUpUpload(kind);
  byId("portal-retry").addEventListener("click", loadPortal);
}
