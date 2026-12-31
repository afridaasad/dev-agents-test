# Billing and Usage: app guide

## Start
From the `billing-and-usage/` folder: `python -m uvicorn app:app`, with `DATABASE_URL` and `DB_SCHEMA` set.

## Pages
All are on the app's front address. The part after `#` picks the page.
- **Sign in** (shown when signed out): fields **Email** and **Password**, button **Sign in**, link
  **Create an owner account**.
- **Create account** (`#/signup`): fields **Email** and **Password** (8 to 200 characters), button
  **Create account**, link **Go to sign in**. Creating an account signs you in.
- **Signed in**: a sidebar with the logo, your email and a **Sign out** button. Owners have **Dashboard**,
  **Plans**, **Customers**, **Usage**, **Invoices** and **History** links. A customer admin has **Home** and
  **Invoices** only.
- **Dashboard** (`#/`, owners only): **Expected income this month** (the plan price of every customer plus their
  extra cost so far), **Overdue total** (unpaid invoices older than 30 days, with a **See invoices** link), a
  table **Customers over their limit** (more than included this month; columns **Customer**, **Plan**,
  **AI calls**, **Minutes**; a name opens the customer) and a table **Customers by plan** (columns **Plan**,
  **Customers**; plans with nobody show 0). Months are UTC.
- **Customer admin, Home** (`#/`): titled with the company's name, with the plan and the **Current month** table
  (same columns and warnings as on the owner's customer page) and the extra cost so far. Read-only.
- **Customer admin, Invoices** (`#/my-invoices`): their own invoices, newest month first, with columns **Month**,
  **Invoice date**, **Plan**, **Total** and **Status**, a **Search** box (plan name) and **Invoice month** and
  **Status** filters. Choose a month to open the invoice.
- **Customer admin, one invoice** (`#/my-invoices/{id}`): titled "Invoice for {company}, {month}", with status,
  invoice date, plan, a table with columns **Description**, **Quantity**, **Unit price** and **Amount**, the
  total, a **Back to invoices** link and a **Print invoice** button, which opens the browser's print window. The
  printed page leaves out the menu, link and button.
- **Invoices** (`#/invoices`, owners only): **Month** (starts as last month, UTC; `YYYY-MM` if your browser has
  no month picker), **Invoice date** (starts as today; empty means today; not in the future and not before the
  month ended) and a **Close month** button, which asks you to confirm. Only finished months can be closed. It
  makes one invoice for each customer of that month who has none yet (plan price plus extra usage) and lists
  their names and totals. Invoices never change, and usage in an invoiced month cannot be recorded or cancelled
  for that customer.
  Below is a table of all invoices, newest month first and then by customer name, with columns **Customer**,
  **Month**, **Invoice date**, **Plan**, **Total**, **Status** (Paid, Unpaid, Overdue) and **Actions** (cards on a
  narrow screen). Choose a customer's name to open that invoice. A row's **Mark paid** or **Mark unpaid** button changes it at once. An unpaid invoice is Overdue
  from the 31st day after its invoice date (UTC). Above the table: a **Search** box (customer or plan name, any
  letter case), an **Invoice month** filter, a **Status** filter (All statuses, Paid, Unpaid (with overdue),
  Overdue) and an **Export CSV** link, which downloads `invoices.csv` with the same filters. A name starting with
  `=`, `+`, `-` or `@` has a `'` in front of it in the file, so a spreadsheet does not run it as a formula.
- **One invoice** (`#/invoices/{id}`, owners only; choose a customer's name in the Invoices table): the same
  page as the customer admin's: titled "Invoice for {company}, {month}", with status, invoice date, plan, the
  lines (**Description**, **Quantity**, **Unit price**, **Amount**), the total, a **Back to invoices** link and
  a **Print invoice** button. **Mark paid** and **Mark unpaid** are in the Invoices table, not on this page.
- **Usage** (`#/usage`, owners only): a table, newest date first, with columns **Date**, **Customer**, **Type**
  (AI calls, Minutes), **Amount**, **Note**, **Status** (Recorded, or Cancelled with the reason) and **Actions**
  (cards on a narrow screen). Above it: a **Search** box (customer name, note or reason, any letter case),
  **Customer**, **Type** and **Status** filters and a **Record usage** button. The form has **Customer**,
  **Date** (starts as today in UTC; not in the future, and not before the month of the customer's **Customer
  since** date), **Type** (starts as AI calls; choose Minutes for minutes), **Amount** (whole number from 1 to 999999999), **Note** (optional, up to 200
  characters) and the buttons **Save usage** and **Cancel**. A recorded row's **Cancel entry** button opens a
  form with **Reason** (1 to 200 characters) and the buttons **Cancel entry** and **Keep entry**. A cancelled
  entry stays in the list, is no longer counted and cannot be restored.
- **Customers** (`#/customers`, owners only): a table by name with columns **Name**, **Admin email**, **Plan**,
  **Customer since**, **Status** (Invited, Invite expired, Active) and **Actions** (cards on a narrow screen),
  a **Search** box (name or email, any letter case), a **Plan** filter and an **Add customer** button. The form
  has **Name** (1 to 100 characters), **Admin email** (not used by any other account or customer), **Plan**,
  **Customer since** (empty means today; not in the future) and the buttons **Save customer** and **Cancel**.
  Saving opens **Invite link** with the full address in the **Link** field, and the buttons **Copy link** and
  **Close**; the link is shown only then.
  A row's **New invite link** asks you to confirm, then shows a new link; the old one stops working.
- **One customer** (`#/customers/{id}`, owners only; choose a name in the Customers table): titled with the
  customer's name, with **Status**, plan, admin email, customer since, a **New invite link** button and a
  **Back to customers** link. Below, **Current month** (UTC) has a table with a row each for AI calls and
  Minutes and columns **Type**, **Used**, **Included**, **Remaining**, **Over included**, **Extra cost** and
  **Warning** (**Near limit** from 80% of the included amount, **Limit reached** from 100%, or as soon as
  anything is used when nothing is included), then the month's total extra cost. Zero and no warning show
  as "0" and "None". Between the two, **New plan** and a **Change plan** button move the customer to another
  plan from the 1st of next month (UTC); this month is not affected. The waiting change is shown above them
  ("Waiting change: ..."). Choosing another plan replaces it, and choosing the current plan removes it.
- **Set password** (the invite link, `#/invite/...`): field **New password** (8 to 200 characters), button
  **Set password**, link **Go to sign in**. It sets the customer admin's password and signs them in. A link
  works once, for 7 days. Using a later link changes the password and signs out the admin's other sessions.
- **Plans** (`#/plans`, owners only): a table of your plans by name, with columns **Name**, **Monthly price**,
  **Included AI calls**, **Included minutes**, **Price per extra call**, **Price per extra minute** and
  **Actions** (cards on a narrow screen), a **Search** box (matches the name, any letter case) and an
  **Add plan** button. **Add plan** and a row's **Edit** open a form with those six fields and the buttons
  **Save plan** and **Cancel**. A row's **Delete** asks you to confirm. A plan that a customer is on, or is
  due to move to, cannot be deleted; one used only in the past disappears from the lists. Name: 1 to 100 characters. Prices:
  US dollars from 0, at most 2 decimals. Included amounts: whole numbers from 0 to 999999999. Two plans may
  have the same name.
- **History** (`#/history`, owners only): who did what and when (times in UTC), newest first. A table with
  columns **When**, **Who**, **Action** and **What** (cards on a narrow screen), a **Search** box (matches who,
  action or what, any letter case) and an **Action** filter: All actions, Added, Changed, Cancelled, Deleted.
  Adding, changing and deleting a plan, adding a customer, changing a customer's plan, making a new invite link, setting a password
  from a link, recording and cancelling usage, making invoices and marking them paid or unpaid are recorded. Before any of these it says "Nothing has happened yet".

A sign-in lasts 30 days, or until you sign out.

## Who can see what
Each owner is fully separate, and a customer admin sees only their own company. Changing an id in an address
does not get round this.
- A second owner asking for the first owner's customer, plan, usage entry or invoice by its id is told it was
  not found (404), in the same words as for an id that does not exist. So is sending the first owner's
  `plan_id` or `customer_id` in a new customer, plan change or usage entry. The second owner's lists, export,
  History and Dashboard hold only their own data, and **Close month** invoices only their own customers.
- A second customer's admin gets 404 (not found) from `GET api/my/invoices/{id}` for another company's
  invoice, and 403 from every "owner only" address.
- An owner gets 403 from the `api/my/` addresses.
- Without signing in, every address that needs a sign-in answers 401.
- In the pages, a second owner opening `#/customers/{id}` or `#/invoices/{id}` of the first owner's customer
  or invoice sees a not found message. A customer admin opening an owner's page sees their own Home instead, and one opening
  `#/my-invoices/{id}` of another company's invoice sees a not found message.

## Endpoints
Every `POST` must send JSON (`Content-Type: application/json`). A refusal answers `{"detail": "<message>"}`.
The sign-in is kept in the cookie `billing_session`.
- `GET health` (no login). Response: `{"commit": "dev"}`, or the contents of the file `COMMIT`.
- `POST api/signup` with `{"email", "password"}`: 201 `{"email", "role": "owner"}`. 400 for a bad email or
  password length, 409 if the email already has an account, or is a customer's admin email whose invite link
  has not been used yet (set the password from the link instead).
- `POST api/signin` with `{"email", "password"}`: 200 `{"email", "role"}`. 401 if either is wrong.
- `POST api/signout` with `{}`: 200 `{"signed_out": true}`.
- `GET api/me`: 200 `{"email", "role"}`, or 401 when not signed in.
- `GET api/history?search=&action=` (owner only; both optional): 200
  `{"entries": [{"at", "who", "action", "what"}]}`, newest first, `at` in UTC. 401 when not signed in,
  403 for a customer admin. History cannot be written or removed through any address.
- Plans (owner only; 401 when not signed in, 403 for a customer admin). A plan is `{"id", "name",
  "monthly_price", "included_ai_calls", "included_minutes", "extra_call_price", "extra_minute_price"}`; prices
  are text such as `"49.00"`, included amounts are numbers.
  - `GET api/plans?search=` (optional): 200 `{"plans": [plan]}`.
  - `POST api/plans` with every field except `id`: 201 plan. 400 for a missing or bad value.
  - `POST api/plans/{id}` with every field except `id`: 200 plan. 400 as above, 404 if it is not your plan.
  - `POST api/plans/{id}/delete` with `{}`: 200 `{"deleted": true}`, 404 if it is not your plan, 409 if a
    customer is on it or due to move to it.
- Customers (owner only; 401 and 403 as above). A customer is `{"id", "name", "email", "plan_id",
  "plan_name", "customer_since", "status"}`; status is `invited`, `invite_expired` or `active`. While a plan
  change is waiting it also has `"next_plan": {"plan_id", "plan_name", "starts_on"}`.
  - `POST api/customers/{id}/plan` with `{"plan_id"}`: 200 customer. 400 without a plan, 404 if the customer or
    plan is not yours, 409 if the customer is already on that plan or due to move to it.
  - `GET api/customers?search=&plan=` (both optional, `plan` is a plan id): 200 `{"customers": [customer]}`.
  - `POST api/customers` with `{"name", "email", "plan_id", "customer_since"}` (`customer_since` optional,
    `YYYY-MM-DD`): 201 customer plus `"invite_link": "#/invite/<token>"`. 400 for a bad value, 404 if the plan
    is not yours, 409 if the email is in use.
  - `GET api/customers/{id}`: 200 customer, 404 if it is not yours.
  - `GET api/customers/{id}/summary`: 200 `{"month": "YYYY-MM", "plan_name", "calls": line, "minutes": line,
    "extra_cost"}`, where a line is `{"used", "included", "remaining", "extra", "extra_cost", "warning"}`;
    `extra_cost` is text such as `"2.18"`, `warning` is `""`, `"Near limit"` or `"Limit reached"`. 404 if the
    customer is not yours.
  - `POST api/customers/{id}/invite` with `{}`: 200 `{"invite_link"}`, 404 if it is not yours.
- Usage (owner only; 401 and 403 as above). An entry is `{"id", "customer_id", "customer_name", "date",
  "type", "amount", "note", "status", "cancel_reason"}`; type is `calls` or `minutes`, status is `recorded`
  or `cancelled`.
  - `GET api/usage?search=&customer=&type=&status=` (all optional, `customer` is a customer id): 200
    `{"usage": [entry]}`, newest date first.
  - `POST api/usage` with `{"customer_id", "date", "type", "amount", "note"}` (`note` optional): 201 entry.
    400 for a bad value, a future date or a date before the customer's first month, 404 if the customer is
    not yours, 409 if that month is already invoiced for the customer.
  - `POST api/usage/{id}/cancel` with `{"reason"}`: 200 entry. 400 without a reason, 404 if the entry is not
    yours, 409 if it is already cancelled or its month is already invoiced.
- `POST api/invoices/close` (owner only; 401 and 403 as above) with `{"month": "YYYY-MM", "invoice_date"}`
  (`invoice_date` optional, `YYYY-MM-DD`): 201 `{"invoices": [invoice]}`, the ones just made, by customer name.
  An invoice is `{"id", "customer_id", "customer_name", "month", "invoice_date", "plan_name", "lines", "total"}`
  and a line is `{"description", "quantity", "unit_price", "amount"}`. 400 for a bad or unfinished month or a
  bad invoice date, 409 if there is no customer to invoice or the month is already invoiced.
- Invoice list (owner only; 401 and 403 as above). A listed invoice is `{"id", "customer_id", "customer_name",
  "month", "invoice_date", "plan_name", "total", "status"}`; status is `paid`, `unpaid` or `overdue`.
  - `GET api/invoices?search=&month=&status=` (all optional, `month` is `YYYY-MM`, `status=unpaid` includes
    overdue ones): 200 `{"invoices": [invoice]}`.
  - `GET api/invoices/{id}`: 200 a listed invoice plus `"lines"` (each `{"description", "quantity",
    "unit_price", "amount"}`), 404 if it is not your invoice.
  - `GET api/invoices/export.csv` with the same filters: 200 CSV file (UTF-8) with the headings `Customer`,
    `Month`, `Invoice date`, `Plan`, `Total (USD)`, `Status`.
  - `POST api/invoices/{id}/paid` with `{"paid": true}` or `{"paid": false}`: 200 invoice. 400 for any other
    value, 404 if it is not your invoice.
- `GET api/dashboard` (owner only; 401 and 403 as above): 200 `{"month": "YYYY-MM", "plans": [{"plan_id",
  "plan_name", "customers"}], "expected_income", "overdue_total", "over_limit": [{"customer_id",
  "customer_name", "plan_name", "calls": {"used", "included"}, "minutes": {"used", "included"}}]}`; amounts are
  text such as `"199.18"`.
- Customer admin only, read-only (401 when not signed in, 403 for an owner). They answer for the signed-in
  admin's own company; all other addresses above that say "owner only" answer 403 to an admin.
  - `GET api/my/summary`: 200, as `GET api/customers/{id}/summary` plus `"customer_name"`.
  - `GET api/my/invoices?search=&month=&status=` (all optional): 200 `{"invoices": [...]}`, listed invoices as
    in the owner's list.
  - `GET api/my/invoices/{id}`: 200 a listed invoice plus `"lines"`, 404 if it is not your company's.
- `POST api/invite` (no login) with `{"token", "password"}`: 200 `{"email", "role": "customer_admin"}` and
  signs in. 400 for a bad password length, 404 if the link is used, replaced, expired or unknown, 409 if the
  email has since got an account of its own.

## Test data
These steps give two owners, two customers, a signed-in customer admin and an overdue invoice. Do them in
order, through the endpoints or with the matching buttons in the pages. An email can have only one account, so
if any below is already taken, use another. Keep each sign-in's cookie apart (in a browser, use a private
window for the second owner and for the admin). All steps after the two sign-ups are done as the first owner,
except step 5.

No passwords are written here. In steps 1, 2 and 5, add a `password` of your own choosing (8 to 200
characters) to what is shown.

1. First owner: `POST api/signup` with `{"email": "owner1@example.com"}` and your password
   (page **Create account**).
2. Second owner, who must see none of what follows: `POST api/signup` with
   `{"email": "owner2@example.com"}` and a password.
3. A plan: `POST api/plans` with `{"name": "Starter", "monthly_price": "49.00", "included_ai_calls": 1000,
   "included_minutes": 500, "extra_call_price": "0.05", "extra_minute_price": "0.29"}` (**Add plan**). Note
   the `id` in the answer.
4. First customer: `POST api/customers` with `{"name": "Acme Builders", "email": "admin@acme.example",
   "plan_id": 1, "customer_since": "2026-03-01"}` (**Add customer**). Use the plan's `id` as `plan_id`. Note
   the customer's `id` and the `invite_link` in the answer.
5. Its admin, not signed in: `POST api/invite` with `{"token": "TOKEN"}` and a password,
   where `TOKEN` is the part of `invite_link` after `#/invite/` (or open the link and use **Set password**).
6. Second customer, whose admin can be set up the same way: `POST api/customers` with
   `{"name": "Beta Homes", "email": "admin@beta.example", "plan_id": 1, "customer_since": "2026-03-01"}`.
7. Usage for the first customer: `POST api/usage` with `{"customer_id": 1, "date": "2026-03-20",
   "type": "calls", "amount": 1100, "note": "March import"}` (**Record usage**). Use the first customer's `id`
   as `customer_id`.
8. Invoices: `POST api/invoices/close` with `{"month": "2026-03", "invoice_date": "2026-04-01"}`
   (**Close month**). The invoice date is more than 30 days ago, so both invoices show as Overdue.

The first customer's invoice for March 2026 totals 54.00 (49.00 plus 100 extra calls at 0.05), and the second
customer's 49.00. For warnings in the current month, record usage dated today: 800 calls in total gives
**Near limit** and 1000 gives **Limit reached**.
