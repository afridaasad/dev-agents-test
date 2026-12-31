// The Invoices page. app.js decides when it is shown.
const closeForm = document.getElementById("close-form");
const closeNote = document.getElementById("close-note");
const closeError = document.getElementById("close-error");
let closeRequest = 0; // an answer that arrives after signing out is not shown

function showCloseNote(text) {
  closeNote.textContent = text;
  closeNote.hidden = !text;
}

// Offers last month and today, both in UTC.
function openInvoices() {
  const now = new Date();
  const lastMonth = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 1, 1));
  closeForm.elements.month.value = lastMonth.toISOString().slice(0, 7);
  closeForm.elements.invoice_date.value = now.toISOString().slice(0, 10);
  closeError.textContent = "";
  showCloseNote("");
}

// Forgets what was shown, so the next account never sees it.
function clearInvoices() {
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
  } else {
    showCloseNote("");
    closeError.textContent = answer.message;
  }
}

closeForm.addEventListener("submit", closeMonth);
