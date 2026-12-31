// The owner's Dashboard, their first page. app.js decides when it is shown.
const dashboardDetail = document.getElementById("dashboard-detail");
const dashboardNote = document.getElementById("dashboard-note");
const dashboardError = document.getElementById("dashboard-error");
let dashboardRequest = 0; // only the answer to the latest request is shown

// A table row from [column name, text or element] pairs.
function dashboardRow(values) {
  const row = document.createElement("tr");
  for (const [label, content] of values) {
    const cell = document.createElement("td");
    cell.dataset.label = label;
    cell.append(content);
    row.append(cell);
  }
  return row;
}

function overLimitRow(customer) {
  const link = document.createElement("a");
  link.href = `#/customers/${customer.customer_id}`;
  link.textContent = customer.customer_name;
  const amount = ({ used, included }) =>
    `${used.toLocaleString("en-US")} used, ${included.toLocaleString("en-US")} included`;
  return dashboardRow([["Customer", link], ["Plan", customer.plan_name],
    ["AI calls", amount(customer.calls)], ["Minutes", amount(customer.minutes)]]);
}

// Shows the rows in their table, or says what to do next when there are none.
function showDashboardList(name, rows, emptyText) {
  document.getElementById(`dashboard-${name}-rows`).replaceChildren(...rows);
  document.getElementById(`dashboard-${name}`).hidden = rows.length === 0;
  const empty = document.getElementById(`dashboard-${name}-empty`);
  empty.textContent = emptyText;
  empty.hidden = rows.length > 0;
}

function showDashboard(data) {
  const hasCustomers = data.plans.some((plan) => plan.customers > 0);
  document.getElementById("dashboard-month").textContent = `This month: ${monthName(data.month)}`;
  document.getElementById("dashboard-income").textContent = `$${data.expected_income}`;
  document.getElementById("dashboard-overdue").textContent = `$${data.overdue_total}`;
  showDashboardList("plans",
    data.plans.map((plan) => dashboardRow([["Plan", plan.plan_name], ["Customers", String(plan.customers)]])),
    "No plans yet. Add your first one on the Plans page.");
  showDashboardList("over-limit", data.over_limit.map(overLimitRow), hasCustomers
    ? "No customer is over their limit this month. Record new usage on the Usage page."
    : "No customers yet. Add one on the Customers page, after adding a plan.");
}

// Forgets what was shown, so the next account never sees it.
function clearDashboard() {
  dashboardRequest += 1;
  dashboardDetail.hidden = true;
  for (const id of ["dashboard-month", "dashboard-income", "dashboard-overdue"]) {
    document.getElementById(id).textContent = "";
  }
  for (const id of ["dashboard-plans-rows", "dashboard-over-limit-rows"]) {
    document.getElementById(id).replaceChildren();
  }
  dashboardNote.hidden = true;
  dashboardError.textContent = "";
}

async function loadDashboard() {
  clearDashboard();
  const request = dashboardRequest;
  dashboardNote.hidden = false;
  const answer = await call("api/dashboard");
  if (request !== dashboardRequest) return;
  dashboardNote.hidden = true;
  if (answer.status === 401) {
    showAccount(null);
  } else if (answer.ok) {
    showDashboard(answer.data);
    dashboardDetail.hidden = false;
  } else {
    dashboardError.textContent = answer.message;
  }
}
