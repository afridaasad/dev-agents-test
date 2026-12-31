// Pages are chosen by the part of the address after "#", so every address stays relative.
const signedOut = document.getElementById("signed-out");
const signedIn = document.getElementById("signed-in");
const signInForm = document.getElementById("signin-form");
const signUpForm = document.getElementById("signup-form");
const NO_ANSWER = "Something went wrong. Check your connection and try again.";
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

function markCurrentPage() {
  const current = location.hash || "#/";
  for (const link of document.querySelectorAll("nav a")) {
    if (link.getAttribute("href") === current) {
      link.setAttribute("aria-current", "page");
    } else {
      link.removeAttribute("aria-current");
    }
  }
}

function showPage() {
  const onHistory = isOwner && location.hash === "#/history";
  const onPlans = isOwner && location.hash === "#/plans";
  document.getElementById("home-page").hidden = onHistory || onPlans;
  document.getElementById("history-page").hidden = !onHistory;
  document.getElementById("plans-page").hidden = !onPlans;
  if (!onPlans) document.getElementById("plan-dialog").close();
  if (onHistory) loadHistory();
  if (onPlans) loadPlans();
}

function showRightForm() {
  signUpForm.hidden = location.hash !== "#/signup";
  signInForm.hidden = !signUpForm.hidden;
}

function showAccount(account) {
  for (const form of [signInForm, signUpForm]) {
    form.reset();
    form.querySelector(".error").textContent = "";
  }
  document.getElementById("signout-error").textContent = "";
  document.getElementById("account-email").textContent = account ? account.email : "";
  signedIn.hidden = !account;
  signedOut.hidden = Boolean(account);
  if (account && location.hash === "#/signup") location.hash = "#/";
  isOwner = Boolean(account) && account.role === "owner";
  document.getElementById("history-link").hidden = !isOwner;
  document.getElementById("plans-link").hidden = !isOwner;
  clearHistory();
  clearPlans();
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
document.getElementById("signout").addEventListener("click", signOut);
window.addEventListener("hashchange", () => {
  showRightForm();
  markCurrentPage();
  showPage();
});
// The page scripts load after this file, so wait for them before showing anything.
window.addEventListener("DOMContentLoaded", start);
