// The Customers page and one customer's page. app.js decides when each is shown.
const customerFilters = document.getElementById("customer-filters");
const customerPlanFilter = document.getElementById("customer-plan-filter");
const customersTable = document.getElementById("customers-table");
const customerRows = document.getElementById("customer-rows");
const customersNote = document.getElementById("customers-note");
const customersError = document.getElementById("customers-error");
const customerAdd = document.getElementById("customer-add");
const customerDialog = document.getElementById("customer-dialog");
const customerForm = document.getElementById("customer-form");
const linkDialog = document.getElementById("link-dialog");
const inviteLink = document.getElementById("invite-link");
const linkNote = document.getElementById("link-note");
const STATUSES = { active: "Active", invited: "Invited", invite_expired: "Invite expired" };
let customersRequest = 0; // only the answer to the latest request is shown
let customersTimer;
const customerHeading = document.getElementById("customer-heading");
const customerDetail = document.getElementById("customer-detail");
const customerFacts = document.getElementById("customer-facts");
const customerNote = document.getElementById("customer-note");
const customerError = document.getElementById("customer-error");
const summaryRows = document.getElementById("summary-rows");
const changePlanForm = document.getElementById("change-plan-form");
const changePlanError = document.getElementById("change-plan-error");
const nextPlan = document.getElementById("next-plan");
let shownCustomer = null; // the one on the customer's page
let customerRequest = 0;

function showCustomersNote(text) {
  customersNote.textContent = text;
  customersNote.hidden = !text;
}

function closeCustomerDialogs() {
  customerDialog.close();
  linkDialog.close();
  inviteLink.value = "";
}

// Forgets what was shown, so the next account never sees it.
function clearCustomers() {
  customersRequest += 1;
  clearTimeout(customersTimer);
  closeCustomerDialogs();
  customerForm.reset();
  customerFilters.reset();
  customerPlanFilter.length = 1;
  customerForm.elements.plan_id.length = 0;
  customerRows.replaceChildren();
  customersTable.hidden = true;
  customersError.textContent = "";
  showCustomersNote("");
  clearCustomer();
}

function clearCustomer() {
  customerRequest += 1;
  shownCustomer = null;
  customerHeading.textContent = "Customer";
  customerDetail.hidden = true;
  customerFacts.textContent = "";
  summaryRows.replaceChildren();
  document.getElementById("summary-title").textContent = "Current month";
  document.getElementById("summary-total").textContent = "";
  customerNote.hidden = true;
  customerError.textContent = "";
  changePlanForm.elements.plan_id.length = 0;
  changePlanError.textContent = "";
  nextPlan.textContent = "";
  nextPlan.hidden = true;
}

function summaryRow(type, line) {
  const row = document.createElement("tr");
  const values = [
    ["Type", type],
    ["Used", line.used.toLocaleString("en-US")],
    ["Included", line.included.toLocaleString("en-US")],
    ["Remaining", line.remaining.toLocaleString("en-US")],
    ["Over included", line.extra.toLocaleString("en-US")],
    ["Extra cost", `$${line.extra_cost}`],
    ["Warning", line.warning],
  ];
  for (const [label, text] of values) {
    const cell = document.createElement("td");
    cell.dataset.label = label;
    if (label === "Warning" && text) {
      const badge = document.createElement("strong");
      badge.className = text === "Limit reached" ? "badge limit" : "badge near";
      badge.textContent = text;
      cell.append(badge);
    } else {
      cell.textContent = text || "None";
    }
    row.append(cell);
  }
  return row;
}

// "2026-03" as "March 2026".
function monthName(month) {
  return new Date(`${month}-01T00:00:00Z`)
    .toLocaleDateString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
}

async function loadCustomer(id) {
  clearCustomer();
  const request = customerRequest;
  customerNote.textContent = "Loading…";
  customerNote.hidden = false;
  const [record, summary, planAnswer] = await Promise.all(
    [call(`api/customers/${id}`), call(`api/customers/${id}/summary`), call("api/plans")]);
  if (request !== customerRequest) return;
  if ([record, summary, planAnswer].some((answer) => answer.status === 401)) {
    showAccount(null);
    return;
  }
  customerNote.hidden = true;
  const failed = [record, summary, planAnswer].find((answer) => !answer.ok);
  if (failed) {
    customerError.textContent = failed.message;
    return;
  }
  shownCustomer = record.data;
  const { name, email, status, customer_since: since } = shownCustomer;
  const { month, plan_name: plan, calls, minutes, extra_cost: total } = summary.data;
  customerHeading.textContent = name;
  customerFacts.textContent =
    `Status: ${STATUSES[status]} · Plan: ${plan} · Admin email: ${email} · Customer since ${since}`;
  document.getElementById("summary-title").textContent = `Current month: ${monthName(month)}`;
  summaryRows.replaceChildren(summaryRow("AI calls", calls), summaryRow("Minutes", minutes));
  document.getElementById("summary-total").textContent = `Extra cost so far this month: $${total}`;
  changePlanForm.elements.plan_id.replaceChildren(new Option("Choose a plan", ""),
    ...planAnswer.data.plans.map((choice) => new Option(choice.name, choice.id)));
  const waiting = shownCustomer.next_plan;
  if (waiting) {
    nextPlan.textContent = `Waiting change: ${waiting.plan_name} from ${waiting.starts_on}. ` +
      `To keep ${plan}, choose it below.`;
    nextPlan.hidden = false;
  }
  customerDetail.hidden = false;
}

async function changePlan(event) {
  event.preventDefault();
  const customer = shownCustomer;
  const button = changePlanForm.querySelector("button");
  changePlanError.textContent = "";
  button.disabled = true;
  const answer = await call(`api/customers/${customer.id}/plan`,
    Object.fromEntries(new FormData(changePlanForm)));
  button.disabled = false;
  if (answer.status === 401) {
    showAccount(null);
  } else if (shownCustomer !== customer) {
    // Another page was opened while this was being saved.
  } else if (answer.ok) {
    await loadCustomer(customer.id);
    changePlanForm.elements.plan_id.focus();
  } else {
    changePlanError.textContent = answer.message;
  }
}

function showLink(title, link) {
  document.getElementById("link-title").textContent = title;
  inviteLink.value = new URL(link, location.href).href;
  linkNote.textContent = "";
  linkDialog.showModal();
  inviteLink.select();
}

async function copyLink() {
  inviteLink.select();
  try {
    await navigator.clipboard.writeText(inviteLink.value);
    linkNote.textContent = "Copied.";
  } catch (error) {
    // Browsers only allow copying over https or on this computer.
    console.error(error);
    linkNote.textContent = "Could not copy. The link is selected: copy it yourself.";
  }
}

async function newLink(customer) {
  const question = `Make a new invite link for "${customer.name}"? Any earlier link stops working.`;
  if (!window.confirm(question)) return;
  const onList = location.hash === "#/customers";
  const error = onList ? customersError : customerError;
  error.textContent = "";
  const answer = await call(`api/customers/${customer.id}/invite`, {});
  if (answer.status === 401) {
    showAccount(null);
  } else if (answer.ok) {
    await (onList ? loadCustomers() : loadCustomer(customer.id));
    showLink(`Invite link for ${customer.name}`, answer.data.invite_link);
  } else {
    error.textContent = answer.message;
  }
}

function customerRow(customer) {
  const row = document.createElement("tr");
  const values = [
    ["Name", customer.name],
    ["Admin email", customer.email],
    ["Plan", customer.plan_name],
    ["Customer since", customer.customer_since],
    ["Status", STATUSES[customer.status]],
  ];
  for (const [label, text] of values) {
    const cell = document.createElement("td");
    cell.dataset.label = label;
    if (label === "Name") {
      const link = document.createElement("a");
      link.href = `#/customers/${customer.id}`;
      link.textContent = text;
      cell.append(link);
    } else {
      cell.textContent = text;
    }
    row.append(cell);
  }
  const actions = document.createElement("td");
  actions.dataset.label = "Actions";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "secondary";
  button.textContent = "New invite link";
  button.setAttribute("aria-label", `New invite link for ${customer.name}`);
  button.addEventListener("click", () => newLink(customer));
  actions.append(button);
  row.append(actions);
  return row;
}

// Fills the plan filter and the plan choice in the form, keeping what is chosen.
function showPlanChoices(plans) {
  for (const [select, first] of [[customerPlanFilter, "All plans"], [customerForm.elements.plan_id, "Choose a plan"]]) {
    const chosen = select.value;
    select.replaceChildren(new Option(first, ""), ...plans.map((plan) => new Option(plan.name, plan.id)));
    select.value = plans.some((plan) => String(plan.id) === chosen) ? chosen : "";
  }
}

async function loadCustomers() {
  const request = ++customersRequest;
  customersError.textContent = "";
  if (customersTable.hidden) showCustomersNote("Loading…");
  const planAnswer = await call("api/plans");
  if (request !== customersRequest) return;
  if (planAnswer.ok) showPlanChoices(planAnswer.data.plans);
  const filters = new URLSearchParams(new FormData(customerFilters));
  const answer = await call(`api/customers?${filters}`);
  if (request !== customersRequest) return;
  if (answer.status === 401) {
    showAccount(null);
    return;
  }
  const customers = answer.ok ? answer.data.customers : [];
  customerRows.replaceChildren(...customers.map(customerRow));
  customersTable.hidden = customers.length === 0;
  if (!answer.ok || !planAnswer.ok) {
    showCustomersNote("");
    customersError.textContent = answer.ok ? planAnswer.message : answer.message;
  } else if (customers.length) {
    showCustomersNote("");
  } else if (filters.get("search").trim() || filters.get("plan")) {
    showCustomersNote("No customer matches. Clear the search or choose All plans.");
  } else if (!planAnswer.data.plans.length) {
    showCustomersNote("No customers yet. First add a plan on the Plans page, then choose Add customer.");
  } else {
    showCustomersNote("No customers yet. Choose Add customer to add your first one.");
  }
}

function openCustomer() {
  customerForm.reset();
  customerForm.querySelector(".error").textContent = "";
  customerDialog.showModal();
}

async function saveCustomer(event) {
  event.preventDefault();
  const button = customerForm.querySelector("button[type=submit]");
  const error = customerForm.querySelector(".error");
  error.textContent = "";
  button.disabled = true;
  const answer = await call("api/customers", Object.fromEntries(new FormData(customerForm)));
  button.disabled = false;
  if (answer.status === 401) {
    showAccount(null);
  } else if (answer.ok) {
    customerDialog.close();
    await loadCustomers();
    showLink(`Invite link for ${answer.data.name}`, answer.data.invite_link);
  } else {
    error.textContent = answer.message;
  }
}

customerAdd.addEventListener("click", openCustomer);
document.getElementById("customer-invite").addEventListener("click", () => newLink(shownCustomer));
document.getElementById("customer-cancel").addEventListener("click", () => customerDialog.close());
document.getElementById("link-copy").addEventListener("click", copyLink);
document.getElementById("link-close").addEventListener("click", () => linkDialog.close());
linkDialog.addEventListener("close", () => { inviteLink.value = ""; });
customerForm.addEventListener("submit", saveCustomer);
changePlanForm.addEventListener("submit", changePlan);
customerFilters.addEventListener("input", () => {
  clearTimeout(customersTimer);
  customersTimer = setTimeout(loadCustomers, 250);
});
customerFilters.addEventListener("submit", (event) => {
  event.preventDefault();
  clearTimeout(customersTimer);
  loadCustomers();
});
