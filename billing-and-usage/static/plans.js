// The Plans page. app.js decides when it is shown.
const planFilters = document.getElementById("plan-filters");
const plansTable = document.getElementById("plans-table");
const planRows = document.getElementById("plan-rows");
const plansNote = document.getElementById("plans-note");
const plansError = document.getElementById("plans-error");
const planAdd = document.getElementById("plan-add");
const planDialog = document.getElementById("plan-dialog");
const planForm = document.getElementById("plan-form");
let plansRequest = 0; // only the answer to the latest request is shown
let plansTimer;
let editedPlan = null; // the id of the plan in the form, or null for a new one

function showPlansNote(text) {
  plansNote.textContent = text;
  plansNote.hidden = !text;
}

// Forgets what was shown, so the next account never sees it.
function clearPlans() {
  plansRequest += 1;
  clearTimeout(plansTimer);
  planDialog.close();
  planForm.reset();
  planFilters.reset();
  planRows.replaceChildren();
  plansTable.hidden = true;
  plansError.textContent = "";
  showPlansNote("");
}

function openPlan(plan) {
  editedPlan = plan ? plan.id : null;
  planForm.reset();
  planForm.querySelector(".error").textContent = "";
  document.getElementById("plan-title").textContent = plan ? `Edit ${plan.name}` : "Add plan";
  if (plan) {
    for (const input of planForm.querySelectorAll("input")) input.value = plan[input.name];
  }
  planDialog.showModal();
}

function planButton(text, plan, action) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "secondary";
  button.textContent = text;
  button.setAttribute("aria-label", `${text} ${plan.name}`);
  button.addEventListener("click", () => action(plan));
  return button;
}

function planRow(plan) {
  const row = document.createElement("tr");
  const values = [
    ["Name", plan.name],
    ["Monthly price", `$${plan.monthly_price}`],
    ["Included AI calls", plan.included_ai_calls.toLocaleString("en-US")],
    ["Included minutes", plan.included_minutes.toLocaleString("en-US")],
    ["Price per extra call", `$${plan.extra_call_price}`],
    ["Price per extra minute", `$${plan.extra_minute_price}`],
  ];
  for (const [label, text] of values) {
    const cell = document.createElement("td");
    cell.dataset.label = label;
    cell.textContent = text;
    row.append(cell);
  }
  const actions = document.createElement("td");
  actions.dataset.label = "Actions";
  const buttons = document.createElement("div");
  buttons.className = "actions";
  buttons.append(planButton("Edit", plan, openPlan), planButton("Delete", plan, deletePlan));
  actions.append(buttons);
  row.append(actions);
  return row;
}

async function loadPlans() {
  const request = ++plansRequest;
  const filters = new URLSearchParams(new FormData(planFilters));
  plansError.textContent = "";
  if (plansTable.hidden) showPlansNote("Loading…");
  const answer = await call(`api/plans?${filters}`);
  if (request !== plansRequest) return;
  if (answer.status === 401) {
    showAccount(null);
    return;
  }
  const plans = answer.ok ? answer.data.plans : [];
  planRows.replaceChildren(...plans.map(planRow));
  plansTable.hidden = plans.length === 0;
  if (!answer.ok) {
    showPlansNote("");
    plansError.textContent = answer.message;
  } else if (plans.length) {
    showPlansNote("");
  } else if (filters.get("search").trim()) {
    showPlansNote("No plan matches. Clear the search to see all plans.");
  } else {
    showPlansNote("No plans yet. Choose Add plan to create your first one.");
  }
}

async function savePlan(event) {
  event.preventDefault();
  const button = planForm.querySelector("button[type=submit]");
  const error = planForm.querySelector(".error");
  error.textContent = "";
  button.disabled = true;
  const address = editedPlan === null ? "api/plans" : `api/plans/${editedPlan}`;
  const answer = await call(address, Object.fromEntries(new FormData(planForm)));
  button.disabled = false;
  if (answer.status === 401) {
    showAccount(null);
  } else if (answer.ok) {
    planDialog.close();
    await loadPlans();
    planAdd.focus();
  } else {
    error.textContent = answer.message;
  }
}

async function deletePlan(plan) {
  if (!window.confirm(`Delete the plan "${plan.name}"? This cannot be undone.`)) return;
  const answer = await call(`api/plans/${plan.id}/delete`, {});
  if (answer.status === 401) {
    showAccount(null);
    return;
  }
  await loadPlans();
  if (!answer.ok) plansError.textContent = answer.message;
  planAdd.focus();
}

planAdd.addEventListener("click", () => openPlan(null));
document.getElementById("plan-cancel").addEventListener("click", () => planDialog.close());
planForm.addEventListener("submit", savePlan);
planFilters.addEventListener("input", () => {
  clearTimeout(plansTimer);
  plansTimer = setTimeout(loadPlans, 250);
});
planFilters.addEventListener("submit", (event) => {
  event.preventDefault();
  clearTimeout(plansTimer);
  loadPlans();
});
