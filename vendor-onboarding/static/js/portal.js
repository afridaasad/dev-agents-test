/* The vendor's own page: their company's details, which can be saved in parts. */
import { api } from "./api.js";
import { onSubmit, showErrors } from "./forms.js";

const byId = (id) => document.getElementById(id);
let app; // what main.js lets this page do: refreshUser, signedOut, notify
let latest = 0; // only the newest load may fill the page

export function clearPortal() {
  latest += 1;
  byId("portal-details").hidden = true;
  byId("portal-loading").hidden = true;
  byId("portal-error").hidden = true;
  byId("profile-form").reset();
  showErrors(byId("profile-form"), "");
  byId("portal-intro").textContent = "";
  byId("portal-known").replaceChildren();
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
    if (load !== latest) return;
    fill(profile);
    byId("portal-details").hidden = false;
  } catch (error) {
    if (load !== latest || (await handled(error))) return;
    byId("portal-error-text").textContent = error.message;
    byId("portal-error").hidden = false;
  }
  byId("portal-loading").hidden = true;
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
  byId("portal-retry").addEventListener("click", loadPortal);
}
