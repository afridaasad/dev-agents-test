// The History page. app.js decides when it is shown.
const historyFilters = document.getElementById("history-filters");
const historyTable = document.getElementById("history-table");
const historyRows = document.getElementById("history-rows");
const historyNote = document.getElementById("history-note");
const historyError = document.getElementById("history-error");
let historyRequest = 0; // only the answer to the latest request is shown
let historyTimer;

function showHistoryNote(text) {
  historyNote.textContent = text;
  historyNote.hidden = !text;
}

// Forgets what was shown, so the next account never sees it.
function clearHistory() {
  historyRequest += 1;
  clearTimeout(historyTimer);
  historyFilters.reset();
  historyRows.replaceChildren();
  historyTable.hidden = true;
  historyError.textContent = "";
  showHistoryNote("");
}

function historyRow(entry) {
  const when = new Date(entry.at).toLocaleString(undefined, {
    timeZone: "UTC", dateStyle: "medium", timeStyle: "short",
  });
  const row = document.createElement("tr");
  const action = entry.action.charAt(0).toUpperCase() + entry.action.slice(1);
  for (const [label, text] of [["When", `${when} UTC`], ["Who", entry.who], ["Action", action], ["What", entry.what]]) {
    const cell = document.createElement("td");
    cell.dataset.label = label;
    cell.textContent = text;
    row.append(cell);
  }
  return row;
}

async function loadHistory() {
  const request = ++historyRequest;
  const filters = new URLSearchParams(new FormData(historyFilters));
  historyError.textContent = "";
  if (historyTable.hidden) showHistoryNote("Loading…");
  const answer = await call(`api/history?${filters}`);
  if (request !== historyRequest) return;
  if (answer.status === 401) {
    showAccount(null);
    return;
  }
  const entries = answer.ok ? answer.data.entries : [];
  historyRows.replaceChildren(...entries.map(historyRow));
  historyTable.hidden = entries.length === 0;
  if (!answer.ok) {
    showHistoryNote("");
    historyError.textContent = answer.message;
  } else if (entries.length) {
    showHistoryNote("");
  } else if (filters.get("search").trim() || filters.get("action")) {
    showHistoryNote("Nothing matches. Clear the search or choose All actions.");
  } else {
    showHistoryNote("Nothing has happened yet. Changes to plans, customers, usage and invoices will appear here.");
  }
}

historyFilters.addEventListener("input", () => {
  clearTimeout(historyTimer);
  historyTimer = setTimeout(loadHistory, 250);
});
historyFilters.addEventListener("submit", (event) => {
  event.preventDefault();
  clearTimeout(historyTimer);
  loadHistory();
});
