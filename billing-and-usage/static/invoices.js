// The Invoices page. app.js decides when it is shown.
const closeForm = document.getElementById("close-form");
const closeNote = document.getElementById("close-note");
const closeError = document.getElementById("close-error");
const invoiceFilters = document.getElementById("invoice-filters");
const invoiceExport = document.getElementById("invoice-export");
const invoicesTable = document.getElementById("invoices-table");
const invoiceRows = document.getElementById("invoice-rows");
const invoicesNote = document.getElementById("invoices-note");
const invoicesError = document.getElementById("invoices-error");
const STATUS_NAMES = { paid: "Paid", unpaid: "Unpaid", overdue: "Overdue" };
let closeRequest = 0; // an answer that arrives after signing out is not shown
let invoiceRequest = 0; // only the answer to the latest request is shown
let invoiceTimer;

function showCloseNote(text) {
  closeNote.textContent = text;
  closeNote.hidden = !text;
}

function showInvoicesNote(text) {
  invoicesNote.textContent = text;
  invoicesNote.hidden = !text;
}

function invoiceRow(invoice) {
  const button = document.createElement("button");
  const paid = invoice.status !== "paid"; // what the button changes it to
  button.type = "button";
  button.className = "secondary";
  button.dataset.id = invoice.id;
  button.textContent = paid ? "Mark paid" : "Mark unpaid";
  button.setAttribute("aria-label",
    `${button.textContent}: invoice for ${invoice.customer_name}, ${invoice.month}`);
  button.addEventListener("click", () => markInvoice(button, invoice.id, paid));
  const link = document.createElement("a");
  link.href = `#/invoices/${invoice.id}`;
  link.textContent = invoice.customer_name;
  return labelledRow([
    ["Customer", link],
    ["Month", invoice.month],
    ["Invoice date", invoice.invoice_date],
    ["Plan", invoice.plan_name],
    ["Total", `$${invoice.total}`],
    ["Status", statusMark(invoice.status)], // from my.js
    ["Actions", button],
  ]);
}

// The export has the same filters as the list.
function invoiceQuery() {
  const filters = new URLSearchParams(new FormData(invoiceFilters));
  invoiceExport.href = `api/invoices/export.csv?${filters}`;
  return filters;
}

async function loadInvoices() {
  const request = ++invoiceRequest;
  invoicesError.textContent = "";
  if (invoicesTable.hidden) showInvoicesNote("Loading…");
  const filters = invoiceQuery();
  const answer = await call(`api/invoices?${filters}`);
  if (request !== invoiceRequest) return;
  if (answer.status === 401) {
    showAccount(null);
    return;
  }
  const invoices = answer.ok ? answer.data.invoices : [];
  invoiceRows.replaceChildren(...invoices.map(invoiceRow));
  invoicesTable.hidden = invoices.length === 0;
  if (!answer.ok) {
    showInvoicesNote("");
    invoicesError.textContent = answer.message;
  } else if (invoices.length) {
    showInvoicesNote("");
  } else if ([...filters.values()].some((value) => value.trim())) {
    showInvoicesNote("No invoices match. Clear the search and month, and set Status to All statuses.");
  } else {
    showInvoicesNote("No invoices yet. Choose a finished month above, then Close month.");
  }
}

async function markInvoice(button, id, paid) {
  invoicesError.textContent = "";
  button.disabled = true;
  const answer = await call(`api/invoices/${id}/paid`, { paid });
  button.disabled = false;
  if (answer.status === 401) {
    showAccount(null);
  } else if (answer.ok) {
    await loadInvoices();
    // The row may have left the list because of the Status filter.
    (invoiceRows.querySelector(`button[data-id="${id}"]`) || invoiceFilters.elements.status).focus();
  } else {
    invoicesError.textContent = answer.message;
  }
}

// Offers last month and today, both in UTC, and shows the invoices.
function openInvoices() {
  const now = new Date();
  const lastMonth = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 1, 1));
  closeForm.elements.month.value = lastMonth.toISOString().slice(0, 7);
  closeForm.elements.invoice_date.value = now.toISOString().slice(0, 10);
  closeError.textContent = "";
  showCloseNote("");
  loadInvoices();
}

// Forgets what was shown, so the next account never sees it.
function clearInvoices() {
  invoiceRequest += 1;
  clearTimeout(invoiceTimer);
  invoiceFilters.reset();
  invoiceQuery();
  invoiceRows.replaceChildren();
  invoicesTable.hidden = true;
  invoicesError.textContent = "";
  showInvoicesNote("");
  closeRequest += 1;
  closeForm.reset();
  closeForm.querySelector("button").disabled = false;
  closeError.textContent = "";
  showCloseNote("");
}

async function closeMonth(event) {
  event.preventDefault();
  const values = Object.fromEntries(new FormData(closeForm));
  if (!confirm(`Close ${values.month} and make its invoices? They cannot be changed afterwards.`)) return;
  const request = ++closeRequest;
  const button = closeForm.querySelector("button");
  closeError.textContent = "";
  showCloseNote("Making invoices…");
  button.disabled = true;
  const answer = await call("api/invoices/close", values);
  if (request !== closeRequest) return;
  button.disabled = false;
  if (answer.status === 401) {
    showAccount(null);
  } else if (answer.ok) {
    const made = answer.data.invoices;
    const list = made.map((each) => `${each.customer_name} $${each.total}`).join(", ");
    showCloseNote(`Made ${made.length} ${made.length === 1 ? "invoice" : "invoices"} for ${values.month}: ${list}.`);
    loadInvoices();
  } else {
    showCloseNote("");
    closeError.textContent = answer.message;
  }
}

closeForm.addEventListener("submit", closeMonth);
invoiceFilters.addEventListener("input", () => {
  invoiceQuery(); // at once, so that Export CSV never uses older filters
  clearTimeout(invoiceTimer);
  invoiceTimer = setTimeout(loadInvoices, 250);
});
invoiceFilters.addEventListener("submit", (event) => {
  event.preventDefault();
  clearTimeout(invoiceTimer);
  loadInvoices();
});
