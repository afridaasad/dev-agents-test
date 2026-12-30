/* The Review queue: approving or rejecting the documents that vendors have uploaded. */
import { api } from "./api.js";
import { onSubmit, showErrors } from "./forms.js";

const byId = (id) => document.getElementById(id);
const KINDS = { insurance: "Insurance certificate", w9: "W-9", safety: "Signed safety form" };
let app; // what main.js lets this page do: refreshUser, signedOut, notify
let latest = 0; // only the newest load may draw the list

function element(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(...children);
  return node;
}

export function clearReview() {
  latest += 1;
  byId("review-list").replaceChildren();
  byId("review-loading").hidden = true;
  byId("review-error").hidden = true;
  byId("review-empty").hidden = true;
}

function showError(message) {
  byId("review-error-text").textContent = message;
  byId("review-error").hidden = !message;
}

/* A sign-in that ended or a role that changed is handled by leaving the page. */
async function handled(error) {
  if (error.status === 401) app.signedOut("Please sign in to continue.");
  else if (error.status === 403) await app.refreshUser();
  else return false;
  return true;
}

export async function loadReview() {
  const load = ++latest;
  showError("");
  byId("review-empty").hidden = true;
  byId("review-list").replaceChildren();
  byId("review-loading").hidden = false;
  try {
    const { documents } = await api("review-queue");
    if (load !== latest) return;
    byId("review-list").replaceChildren(...documents.map(card));
    byId("review-empty").hidden = documents.length > 0;
  } catch (error) {
    if (load !== latest || (await handled(error))) return;
    showError(error.message);
  }
  byId("review-loading").hidden = true;
}

/* Sends one decision. A refused reason is left to the form, which shows it beside the field. */
async function decide(item, path, body, done) {
  app.notify("");
  showError("");
  const load = latest;
  const buttons = item.querySelectorAll("button");
  buttons.forEach((button) => { button.disabled = true; });
  try {
    await api(path, body);
    if (load !== latest) return;
    item.remove(); // the others stay, with any reason being typed
    byId("review-empty").hidden = byId("review-list").children.length > 0;
    app.notify(done);
    document.querySelector("#view-review h1").focus();
  } catch (error) {
    if (await handled(error)) return;
    if (error.status === 400) throw error;
    if (load !== latest) return;
    // Someone else got there first, or the document changed: show the queue as it is now.
    if (error.status === 404 || error.status === 409) await loadReview();
    showError(error.message);
    byId("review-error").scrollIntoView({ block: "nearest" });
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

function card(version) {
  const name = `${KINDS[version.kind]} from ${version.company_name}`;
  const item = element("li", { className: "card" });

  let detail = ", uploaded " + new Date(version.uploaded_at).toLocaleString();
  if (version.expires_on) detail += ", expires " + version.expires_on;

  const approve = element("button", { type: "button", className: "button" }, "Approve");
  approve.setAttribute("aria-label", "Approve " + name);
  approve.addEventListener("click", () => {
    if (!window.confirm("Approve the " + name + "? This cannot be changed.")) return;
    decide(item, `documents/${version.id}/approve`, {}, "You approved the " + name + ".");
  });

  const id = "reason-" + version.id;
  const reason = element("textarea", { id, name: "reason", rows: 2 });
  reason.setAttribute("aria-describedby", id + "-error");
  const reject = element("button", { type: "submit", className: "button danger" }, "Reject");
  reject.setAttribute("aria-label", "Reject " + name);
  const formError = element("p", { className: "error form-error", hidden: true });
  formError.setAttribute("role", "alert");
  const form = element("form", { noValidate: true }, formError,
    element("div", { className: "field" },
      element("label", { htmlFor: id }, "Reason for rejecting (the vendor sees it)"), reason,
      element("p", { id: id + "-error", className: "field-error" })),
    reject);
  onSubmit(form, async () => {
    const text = reason.value.trim();
    if (!text) {
      showErrors(form, "Check the marked fields and try again.", { reason: "Say why you are rejecting it." });
      return;
    }
    if (!window.confirm("Reject the " + name + "? This cannot be changed.")) return;
    await decide(item, `documents/${version.id}/reject`, { reason: text }, "You rejected the " + name + ".");
  });

  item.append(
    element("h2", {}, name),
    element("p", {}, element("a", { href: `api/documents/${version.id}/file` }, version.file_name), detail),
    element("p", {}, element("a", { href: "#/vendor/" + version.vendor_id }, `Open ${version.company_name}'s page`)),
    element("p", {}, approve),
    form);
  return item;
}

export function setUpReview(handlers) {
  app = handlers;
  byId("review-retry").addEventListener("click", loadReview);
}
