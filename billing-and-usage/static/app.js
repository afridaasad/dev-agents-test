// Pages are chosen by the part of the address after "#", so every address stays relative.
const signedOut = document.getElementById("signed-out");
const signedIn = document.getElementById("signed-in");
const signInForm = document.getElementById("signin-form");
const signUpForm = document.getElementById("signup-form");
const inviteForm = document.getElementById("invite-form");
const NO_ANSWER = "Something went wrong. Check your connection and try again.";
const INVITE = "#/invite/";
let signedInAs = null;
let isOwner = false;

// Sends a request. A body makes it a change. Failures come back as a plain message.
async function call(address, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  try {
    const response = await fetch(address, options);
    const data = await response.json();
    return { ok: response.ok, status: response.status, data, message: data.detail || NO_ANSWER };
  } catch (error) {
    console.error(error);
    return { ok: false, status: 0, data: {}, message: NO_ANSWER };
  }
}

// A table row from [column name, text or element] pairs. The names label the cells on a narrow screen.
function labelledRow(values) {
  const row = document.createElement("tr");
  for (const [label, content] of values) {
    const cell = document.createElement("td");
    cell.dataset.label = label;
    cell.append(content);
    row.append(cell);
  }
  return row;
}

function markCurrentPage() {
  const current = location.hash || "#/";
  for (const link of document.querySelectorAll("nav a")) {
    const href = link.getAttribute("href");
    // A record's page, such as #/customers/5, belongs to its list.
    if (current === href || current.startsWith(`${href}/`)) {
      link.setAttribute("aria-current", "page");
    } else {
      link.removeAttribute("aria-current");
    }
  }
}

function showPage() {
  const onHistory = isOwner && location.hash === "#/history";
  const onPlans = isOwner && location.hash === "#/plans";
  const onCustomers = isOwner && location.hash === "#/customers";
  const onUsage = isOwner && location.hash === "#/usage";
  const onInvoices = isOwner && location.hash === "#/invoices";
  const customerId = isOwner ? (location.hash.match(/^#\/customers\/([0-9]+)$/) || [])[1] : undefined;
  // A customer admin has pages of their own. Their home page is their current usage.
  const isAdmin = signedInAs?.role === "customer_admin";
  const onMyInvoices = isAdmin && location.hash === "#/my-invoices";
  const myInvoiceId = isAdmin ? (location.hash.match(/^#\/my-invoices\/([0-9]+)$/) || [])[1] : undefined;
  const onMyUsage = isAdmin && !onMyInvoices && !myInvoiceId;
  // Both kinds of account see one invoice on the same page, each at their own address.
  const invoiceId = isOwner ? (location.hash.match(/^#\/invoices\/([0-9]+)$/) || [])[1] : myInvoiceId;
  document.getElementById("my-usage-page").hidden = !onMyUsage;
  document.getElementById("my-invoices-page").hidden = !onMyInvoices;
  document.getElementById("my-invoice-page").hidden = !invoiceId;
  if (onMyUsage) loadMyUsage();
  if (onMyInvoices) loadMyInvoices();
  if (invoiceId) loadMyInvoice(invoiceId);
  const onDashboard =
    !(isAdmin || onHistory || onPlans || onCustomers || onUsage || onInvoices || customerId || invoiceId);
  document.getElementById("dashboard-page").hidden = !onDashboard;
  if (onDashboard && isOwner) loadDashboard();
  document.getElementById("invoices-page").hidden = !onInvoices;
  if (onInvoices) openInvoices();
  document.getElementById("customer-page").hidden = !customerId;
  document.getElementById("usage-page").hidden = !onUsage;
  if (!onUsage) closeUsageDialogs();
  if (onUsage) loadUsage();
  document.getElementById("history-page").hidden = !onHistory;
  document.getElementById("plans-page").hidden = !onPlans;
  document.getElementById("customers-page").hidden = !onCustomers;
  if (!onPlans) document.getElementById("plan-dialog").close();
  closeCustomerDialogs();
  if (customerId) loadCustomer(customerId);
  if (onHistory) loadHistory();
  if (onPlans) loadPlans();
  if (onCustomers) loadCustomers();
}

// An invite link shows its own form, even to someone who is already signed in.
function showRightForm() {
  const inviting = location.hash.startsWith(INVITE);
  signedIn.hidden = !signedInAs || inviting;
  signedOut.hidden = Boolean(signedInAs) && !inviting;
  inviteForm.hidden = !inviting;
  signUpForm.hidden = inviting || location.hash !== "#/signup";
  signInForm.hidden = inviting || !signUpForm.hidden;
}

function showAccount(account) {
  signedInAs = account;
  for (const form of [signInForm, signUpForm, inviteForm]) {
    form.reset();
    form.querySelector(".error").textContent = "";
  }
  document.getElementById("signout-error").textContent = "";
  document.getElementById("account-email").textContent = account ? account.email : "";
  if (account && location.hash === "#/signup") location.hash = "#/";
  isOwner = Boolean(account) && account.role === "owner";
  document.getElementById("home-link").textContent = isOwner ? "Dashboard" : "Home";
  document.getElementById("history-link").hidden = !isOwner;
  document.getElementById("plans-link").hidden = !isOwner;
  document.getElementById("customers-link").hidden = !isOwner;
  document.getElementById("usage-link").hidden = !isOwner;
  document.getElementById("invoices-link").hidden = !isOwner;
  document.getElementById("my-invoices-link").hidden = account?.role !== "customer_admin";
  clearDashboard();
  clearMine();
  clearInvoices();
  clearHistory();
  clearPlans();
  clearCustomers();
  clearUsage();
  showRightForm();
  markCurrentPage();
  showPage();
}

async function submitAccount(event, address) {
  event.preventDefault();
  const form = event.target;
  const button = form.querySelector("button");
  const error = form.querySelector(".error");
  error.textContent = "";
  button.disabled = true;
  const answer = await call(address, {
    email: form.elements.email.value,
    password: form.elements.password.value,
  });
  button.disabled = false;
  if (answer.ok) showAccount(answer.data);
  else error.textContent = answer.message;
}

async function acceptInvite(event) {
  event.preventDefault();
  const button = inviteForm.querySelector("button");
  const error = inviteForm.querySelector(".error");
  error.textContent = "";
  button.disabled = true;
  const answer = await call("api/invite", {
    token: location.hash.slice(INVITE.length),
    password: inviteForm.elements.password.value,
  });
  button.disabled = false;
  if (!answer.ok) {
    error.textContent = answer.message;
    return;
  }
  // Takes the used link out of the address and out of the browser's history.
  history.replaceState(null, "", "#/");
  showAccount(answer.data);
}

async function signOut() {
  const answer = await call("api/signout", {});
  if (!answer.ok) {
    document.getElementById("signout-error").textContent = answer.message;
    return;
  }
  location.hash = "#/";
  showAccount(null);
}

async function start() {
  const answer = await call("api/me");
  showAccount(answer.ok ? answer.data : null);
  if (!answer.ok && answer.status !== 401) {
    for (const form of [signInForm, signUpForm]) form.querySelector(".error").textContent = answer.message;
  }
}

signInForm.addEventListener("submit", (event) => submitAccount(event, "api/signin"));
signUpForm.addEventListener("submit", (event) => submitAccount(event, "api/signup"));
inviteForm.addEventListener("submit", acceptInvite);
document.getElementById("signout").addEventListener("click", signOut);
window.addEventListener("hashchange", () => {
  showRightForm();
  markCurrentPage();
  showPage();
});
// The page scripts load after this file, so wait for them before showing anything.
window.addEventListener("DOMContentLoaded", start);
