/* Errors beside fields, and sending a form once. */

export function showErrors(form, message, fields = {}) {
  const box = form.querySelector(".form-error");
  box.textContent = message;
  box.hidden = !message;
  let first;
  // A fieldset is a group of checkboxes that shares one error.
  const described = "input[aria-describedby], select[aria-describedby], textarea[aria-describedby],"
    + " fieldset[aria-describedby]";
  for (const input of form.querySelectorAll(described)) {
    const text = fields[input.name] || "";
    document.getElementById(input.id + "-error").textContent = text;
    input.setAttribute("aria-invalid", text ? "true" : "false");
    if (text && !first) first = input;
  }
  if (first) (first.querySelector("input") || first).focus();
}

export function onSubmit(form, send) {
  const button = form.querySelector("button[type=submit]");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (button.disabled) return;
    button.disabled = true;
    showErrors(form, "");
    try {
      await send(Object.fromEntries(new FormData(form)));
    } catch (error) {
      if (!error.status) console.error(error);
      showErrors(form, error.message, error.fields);
      if (error.companies) offerCompanies(form, error.companies);
    } finally {
      button.disabled = false;
    }
  });
}

/* Sign in only: the password fits accounts in more than one company. */
function offerCompanies(form, companies) {
  const list = form.querySelector("#signin-companies");
  clearCompanies(form);
  for (const company of companies) {
    const label = document.createElement("label");
    const radio = document.createElement("input");
    radio.type = "radio";
    radio.name = "company_id";
    radio.value = company.id;
    label.append(radio, " " + company.name);
    list.append(label);
  }
  list.hidden = false;
  list.querySelector("input").focus();
}

export function clearCompanies(form) {
  const list = form.querySelector("#signin-companies"); // other forms have groups of fields of their own
  if (!list) return;
  list.querySelectorAll("label").forEach((label) => label.remove());
  list.hidden = true;
}
