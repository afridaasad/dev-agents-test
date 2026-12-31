/* What more than one page needs. */

export function element(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(...children);
  return node;
}

/* The documents a vendor uploads, named as inside a sentence. */
export const KINDS = { insurance: "insurance certificate", w9: "W-9", safety: "signed safety form" };

/* The same name where it starts a line or a heading. */
export const kindTitle = (kind) => KINDS[kind].charAt(0).toUpperCase() + KINDS[kind].slice(1);

/* When a version was uploaded and, if it does, when it expires. Follows the file name. */
export function uploadedText(version) {
  const text = ", uploaded " + new Date(version.uploaded_at).toLocaleString();
  return version.expires_on ? text + ", expires " + version.expires_on : text;
}

/* The coloured label saying where one version stands. */
function decisionLabel(version) {
  const [text, style] = {
    approved: ["Approved", "status-approved"],
    rejected: ["Rejected", "status-changes-needed"],
  }[version.decision] || ["Waiting for review", "status-waiting-for-review"];
  return element("span", { className: "label " + style }, text);
}

/* One line of a list of versions. With a title, for a list that mixes kinds, the line starts with it. */
export function versionItem(version, current, title) {
  const which = element("span", { className: "label" }, current ? "Current version" : "Earlier version");
  const link = element("a", { href: `api/documents/${version.id}/file` }, version.file_name);
  const detail = uploadedText(version);
  const item = element("li");
  if (title) item.append(title + ": ", link, detail, " ", which);
  else item.append(which, " ", link, detail);
  // An earlier version that nobody decided is not waiting for anything.
  if (version.decision || current) item.append(" ", decisionLabel(version));
  if (version.reason) item.append(element("p", { className: "reason" }, "Reason: " + version.reason));
  return item;
}

/* Copies the link shown in input, and says in result how that went. */
export async function copyLink(input, result) {
  try {
    await navigator.clipboard.writeText(input.value);
    result.textContent = "Link copied.";
  } catch (error) {
    // Browsers only allow copying on https or localhost.
    console.warn(error);
    input.select();
    result.textContent = "Could not copy. The link is selected, so copy it yourself.";
  }
}

/* A sign-in that ended or a role that changed is handled by leaving the page.
   app is what main.js lets the page do. True when there is nothing left to show. */
export async function handled(app, error) {
  if (error.status === 401) app.signedOut("Please sign in to continue.");
  else if (error.status === 403) await app.refreshUser();
  else return false;
  return true;
}
