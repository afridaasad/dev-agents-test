// A customer admin's pages: current usage, invoices and one invoice. app.js decides when each is shown.
const myHeading = document.getElementById("my-heading");
const myDetail = document.getElementById("my-detail");
const myNote = document.getElementById("my-note");
const myError = document.getElementById("my-error");
const mySummaryRows = document.getElementById("my-summary-rows");
const myInvoiceFilters = document.getElementById("my-invoice-filters");
const myInvoicesTable = document.getElementById("my-invoices-table");
const myInvoiceRows = document.getElementById("my-invoice-rows");
const myInvoicesNote = document.getElementById("my-invoices-note");
const myInvoicesError = document.getElementById("my-invoices-error");
const myInvoiceHeading = document.getElementById("my-invoice-heading");
const myInvoiceDetail = document.getElementById("my-invoice-detail");
const myInvoiceNote = document.getElementById("my-invoice-note");
const myInvoiceError = document.getElementById("my-invoice-error");
const myLineRows = document.getElementById("my-line-rows");
// Only the answer to the latest request is shown.
let myUsageRequest = 0;
let myInvoicesRequest = 0;
let myInvoiceRequest = 0;
let myInvoicesTimer;

function showNote(note, text) {
  note.textContent = text;
  note.hidden = !text;
}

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

function statusMark(status) {
  const mark = document.createElement("span");
  if (status === "overdue") mark.className = "badge limit";
  mark.textContent = STATUS_NAMES[status];
  return mark;
}

async function loadMyUsage() {
  const request = ++myUsageRequest;
  myError.textContent = "";
  myDetail.hidden = true;
  showNote(myNote, "Loading…");
  const answer = await call("api/my/summary");
  if (request !== myUsageRequest) return;
  if (answer.status === 401) {
    showAccount(null);
    return;
  }
  showNote(myNote, "");
  if (!answer.ok) {
    myError.textContent = answer.message;
    return;
  }
  const { customer_name: name, month, plan_name: plan, calls, minutes, extra_cost: total } = answer.data;
  myHeading.textContent = name;
  document.getElementById("my-facts").textContent = `Plan: ${plan}`;
  document.getElementById("my-summary-title").textContent = `Current month: ${monthName(month)}`;
  mySummaryRows.replaceChildren(summaryRow("AI calls", calls), summaryRow("Minutes", minutes));
  document.getElementById("my-summary-total").textContent = `Extra cost so far this month: $${total}`;
  myDetail.hidden = false;
}

function myInvoiceRow(invoice) {
  const link = document.createElement("a");
  link.href = `#/my-invoices/${invoice.id}`;
  link.textContent = monthName(invoice.month);
  return labelledRow([
    ["Month", link],
    ["Invoice date", invoice.invoice_date],
    ["Plan", invoice.plan_name],
    ["Total", `$${invoice.total}`],
    ["Status", statusMark(invoice.status)],
  ]);
}

async function loadMyInvoices() {
  const request = ++myInvoicesRequest;
  myInvoicesError.textContent = "";
  if (myInvoicesTable.hidden) showNote(myInvoicesNote, "Loading…");
  const filters = new URLSearchParams(new FormData(myInvoiceFilters));
  const answer = await call(`api/my/invoices?${filters}`);
  if (request !== myInvoicesRequest) return;
  if (answer.status === 401) {
    showAccount(null);
    return;
  }
  const invoices = answer.ok ? answer.data.invoices : [];
  myInvoiceRows.replaceChildren(...invoices.map(myInvoiceRow));
  myInvoicesTable.hidden = invoices.length === 0;
  if (!answer.ok) {
    showNote(myInvoicesNote, "");
    myInvoicesError.textContent = answer.message;
  } else if (invoices.length) {
    showNote(myInvoicesNote, "");
  } else if ([...filters.values()].some((value) => value.trim())) {
    showNote(myInvoicesNote, "No invoices match. Clear the search and month, and set Status to All statuses.");
  } else {
    showNote(myInvoicesNote, "No invoices yet. An invoice appears here after a month is closed. " +
      "See Home for this month's usage.");
  }
}

function clearMyInvoice() {
  myInvoiceRequest += 1;
  myInvoiceHeading.textContent = "Invoice";
  myInvoiceDetail.hidden = true;
  myLineRows.replaceChildren();
  document.getElementById("my-invoice-facts").textContent = "";
  document.getElementById("my-invoice-status").replaceChildren();
  document.getElementById("my-invoice-total").textContent = "";
  myInvoiceError.textContent = "";
  showNote(myInvoiceNote, "");
}

async function loadMyInvoice(id) {
  clearMyInvoice();
  const request = myInvoiceRequest;
  showNote(myInvoiceNote, "Loading…");
  const answer = await call(`api/my/invoices/${id}`);
  if (request !== myInvoiceRequest) return;
  if (answer.status === 401) {
    showAccount(null);
    return;
  }
  showNote(myInvoiceNote, "");
  if (!answer.ok) {
    myInvoiceError.textContent = answer.message;
    return;
  }
  const invoice = answer.data;
  myInvoiceHeading.textContent = `Invoice for ${invoice.customer_name}, ${monthName(invoice.month)}`;
  document.getElementById("my-invoice-status").replaceChildren("Status: ", statusMark(invoice.status));
  document.getElementById("my-invoice-facts").textContent =
    `Invoice date: ${invoice.invoice_date} · Plan: ${invoice.plan_name}`;
  myLineRows.replaceChildren(...invoice.lines.map((line) => labelledRow([
    ["Description", line.description],
    ["Quantity", line.quantity.toLocaleString("en-US")],
    ["Unit price", `$${line.unit_price}`],
    ["Amount", `$${line.amount}`],
  ])));
  document.getElementById("my-invoice-total").textContent = `Total: $${invoice.total}`;
  myInvoiceDetail.hidden = false;
}

// Forgets what was shown, so the next account never sees it.
function clearMine() {
  myUsageRequest += 1;
  myHeading.textContent = "Your usage";
  myDetail.hidden = true;
  mySummaryRows.replaceChildren();
  document.getElementById("my-facts").textContent = "";
  document.getElementById("my-summary-total").textContent = "";
  myError.textContent = "";
  showNote(myNote, "");
  myInvoicesRequest += 1;
  clearTimeout(myInvoicesTimer);
  myInvoiceFilters.reset();
  myInvoiceRows.replaceChildren();
  myInvoicesTable.hidden = true;
  myInvoicesError.textContent = "";
  showNote(myInvoicesNote, "");
  clearMyInvoice();
}

document.getElementById("my-invoice-print").addEventListener("click", () => window.print());
myInvoiceFilters.addEventListener("input", () => {
  clearTimeout(myInvoicesTimer);
  myInvoicesTimer = setTimeout(loadMyInvoices, 250);
});
myInvoiceFilters.addEventListener("submit", (event) => {
  event.preventDefault();
  clearTimeout(myInvoicesTimer);
  loadMyInvoices();
});
