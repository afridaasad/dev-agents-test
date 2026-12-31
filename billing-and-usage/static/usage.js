// The Usage page. app.js decides when it is shown.
const usageFilters = document.getElementById("usage-filters");
const usageCustomerFilter = document.getElementById("usage-customer-filter");
const usageTable = document.getElementById("usage-table");
const usageRows = document.getElementById("usage-rows");
const usageNote = document.getElementById("usage-note");
const usageError = document.getElementById("usage-error");
const usageAdd = document.getElementById("usage-add");
const usageDialog = document.getElementById("usage-dialog");
const usageForm = document.getElementById("usage-form");
const cancelDialog = document.getElementById("cancel-dialog");
const cancelForm = document.getElementById("cancel-form");
const TYPE_NAMES = { calls: "AI calls", minutes: "Minutes" };
let usageRequest = 0; // only the answer to the latest request is shown
let usageTimer;
let cancelledEntry = null; // the id of the entry in the cancel form

function showUsageNote(text) {
  usageNote.textContent = text;
  usageNote.hidden = !text;
}

function closeUsageDialogs() {
  usageDialog.close();
  cancelDialog.close();
}

// Forgets what was shown, so the next account never sees it.
function clearUsage() {
  usageRequest += 1;
  clearTimeout(usageTimer);
  closeUsageDialogs();
  usageForm.reset();
  cancelForm.reset();
  usageFilters.reset();
  usageCustomerFilter.length = 1;
  usageForm.elements.customer_id.length = 0;
  document.getElementById("cancel-what").textContent = "";
  usageRows.replaceChildren();
  usageTable.hidden = true;
  usageError.textContent = "";
  showUsageNote("");
}

function openCancel(entry) {
  cancelledEntry = entry.id;
  cancelForm.reset();
  cancelForm.querySelector(".error").textContent = "";
  document.getElementById("cancel-what").textContent =
    `${entry.amount.toLocaleString("en-US")} ${TYPE_NAMES[entry.type]} for ${entry.customer_name} on ${entry.date}`;
  cancelDialog.showModal();
}

function usageRow(entry) {
  const row = document.createElement("tr");
  const values = [
    ["Date", entry.date],
    ["Customer", entry.customer_name],
    ["Type", TYPE_NAMES[entry.type]],
    ["Amount", entry.amount.toLocaleString("en-US")],
    ["Note", entry.note],
    ["Status", entry.status === "cancelled" ? `Cancelled: ${entry.cancel_reason}` : "Recorded"],
  ];
  for (const [label, text] of values) {
    const cell = document.createElement("td");
    cell.dataset.label = label;
    cell.textContent = text;
    row.append(cell);
  }
  const actions = document.createElement("td");
  actions.dataset.label = "Actions";
  if (entry.status === "recorded") {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "secondary";
    button.textContent = "Cancel entry";
    button.setAttribute("aria-label",
      `Cancel entry: ${entry.amount} ${TYPE_NAMES[entry.type]} for ${entry.customer_name} on ${entry.date}`);
    button.addEventListener("click", () => openCancel(entry));
    actions.append(button);
  }
  row.append(actions);
  return row;
}

// Fills the customer filter and the customer choice in the form, keeping what is chosen.
function showCustomerChoices(customers) {
  const selects = [[usageCustomerFilter, "All customers"], [usageForm.elements.customer_id, "Choose a customer"]];
  for (const [select, first] of selects) {
    const chosen = select.value;
    select.replaceChildren(new Option(first, ""), ...customers.map((each) => new Option(each.name, each.id)));
    select.value = customers.some((each) => String(each.id) === chosen) ? chosen : "";
  }
}

async function loadUsage() {
  const request = ++usageRequest;
  usageError.textContent = "";
  if (usageTable.hidden) showUsageNote("Loading…");
  const customerAnswer = await call("api/customers");
  if (request !== usageRequest) return;
  if (customerAnswer.ok) showCustomerChoices(customerAnswer.data.customers);
  const filters = new URLSearchParams(new FormData(usageFilters));
  const answer = await call(`api/usage?${filters}`);
  if (request !== usageRequest) return;
  if (answer.status === 401) {
    showAccount(null);
    return;
  }
  const entries = answer.ok ? answer.data.usage : [];
  usageRows.replaceChildren(...entries.map(usageRow));
  usageTable.hidden = entries.length === 0;
  if (!answer.ok || !customerAnswer.ok) {
    showUsageNote("");
    usageError.textContent = answer.ok ? customerAnswer.message : answer.message;
  } else if (entries.length) {
    showUsageNote("");
  } else if ([...filters.values()].some((value) => value.trim())) {
    showUsageNote("No usage matches. Clear the search and set the filters back to All.");
  } else if (!customerAnswer.data.customers.length) {
    showUsageNote("No usage yet. First add a customer on the Customers page, then choose Record usage.");
  } else {
    showUsageNote("No usage yet. Choose Record usage to add the first entry.");
  }
}

function openUsage() {
  usageForm.reset();
  usageForm.querySelector(".error").textContent = "";
  usageForm.elements.customer_id.value = usageCustomerFilter.value;
  usageForm.elements.date.value = new Date().toISOString().slice(0, 10); // today in UTC
  usageDialog.showModal();
}

// Sends one of the two forms, and shows the list again once it is saved.
async function sendUsageForm(event, dialog, address) {
  event.preventDefault();
  const form = event.target;
  const button = form.querySelector("button[type=submit]");
  const error = form.querySelector(".error");
  error.textContent = "";
  button.disabled = true;
  const answer = await call(address, Object.fromEntries(new FormData(form)));
  button.disabled = false;
  if (answer.status === 401) {
    showAccount(null);
  } else if (answer.ok) {
    dialog.close();
    await loadUsage();
    usageAdd.focus();
  } else {
    error.textContent = answer.message;
  }
}

usageAdd.addEventListener("click", openUsage);
document.getElementById("usage-close").addEventListener("click", () => usageDialog.close());
document.getElementById("cancel-keep").addEventListener("click", () => cancelDialog.close());
usageForm.addEventListener("submit", (event) => sendUsageForm(event, usageDialog, "api/usage"));
cancelForm.addEventListener("submit", (event) =>
  sendUsageForm(event, cancelDialog, `api/usage/${cancelledEntry}/cancel`));
usageFilters.addEventListener("input", () => {
  clearTimeout(usageTimer);
  usageTimer = setTimeout(loadUsage, 250);
});
usageFilters.addEventListener("submit", (event) => {
  event.preventDefault();
  clearTimeout(usageTimer);
  loadUsage();
});
