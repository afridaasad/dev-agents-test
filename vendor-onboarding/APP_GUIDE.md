# Vendor Onboarding: how to use it

A construction company invites subcontractors, collects their details and documents, reviews them and sees who is
cleared to work. It has sign-up and sign-in, the Dashboard, the vendor list and each vendor's page, invite links, the
vendor's own page, the Review queue, the Team page and password links.

## Pages
Open the app's address. Pages are chosen by the part after `#`. Signed out you land on `#/signin`; signed in, on
`#/dashboard` (vendors on `#/portal`).

- **Sign in** (`#/signin`): fields "Email", "Password"; button "Sign in"; link "Create a company account". If the
  password fits accounts in more than one company, a "Company" choice appears: pick one and press "Sign in" again.
- **Create a company account** (`#/signup`): fields "Company name", "Your name", "Email", "Password"; button
  "Create account"; link "Sign in".
- **Dashboard** (`#/dashboard`, Admins and Reviewers): "Needs attention" has "Documents waiting for review" (opens the
  Review queue) and "Vendors with insurance expiring in 30 days"; "Vendors by status" has one number for each status.
  Every number is a link to the matching list: the Vendors page opens with that filter chosen, replacing any earlier
  search and filters. With no vendors it says "There are no vendors yet." instead, with a "Go to Vendors" link for an
  Admin.
- **Vendors** (`#/vendors`, Admins and Reviewers): "All vendors" lists 25 to a page; each row has the company name (a
  link to its page), a status label, contact name, email, phone, trades and the insurance expiry date if there is one.
  Above it: "Search by name" (part of the company or contact name), "Status", "Trade", "Insurance expiry" ("Any date" or
  "Expiring in 30 days"), "Sort by" and "Order", applied with the button "Show vendors" (or Enter); "Clear" resets them.
  "Previous" and "Next" appear when there is more than one page. "Export to CSV" downloads `vendors.csv` with every
  vendor that fits the search and filters last applied, on all pages. Admins also get "Add a vendor" below the list (the
  button "Add a vendor" at the top jumps to it), with "Company name", "Contact name", "Email", "Phone", "Trade" (a fixed
  list) and the button "Add vendor". A message confirms the vendor was added, and a link "Edit or remove <company name>"
  opens its page.
- **Vendor** (`#/vendor/<id>`, Admins and Reviewers): at the top, "Status:" with a coloured label (see "Vendor status"
  below). "Profile" shows the company details, address, tax ID and trades ("Not filled in yet" when empty).
  "Documents" lists every uploaded version, newest first, marked "Current version" or "Earlier version", with its
  decision and reason; the file name downloads it. "History" lists every change, newest first: when, who, what. A
  Reviewer sees only these, with the link "Back to Review queue". An Admin also has the link "Back to Vendors" and the
  following. "Edit details" has the same five fields and the button
  "Save changes". "Email" is read-only once the vendor has set a password. "Remove vendor" asks for confirmation,
  then returns to Vendors. "Invite link" has the button "Create invite link", which shows an "Invite link" box with a
  "Copy link" button. Once the vendor has set a password, the button is replaced by a message, and a "Password reset"
  section appears with the button "Create reset link", which shows a "Password reset link" box with a "Copy link"
  button. The vendor opens that link, sets a new password on "Set your password" and signs in with it.
- **Your invite** (the invite link, `#/invite/<token>`): says who is invited and which email they sign in with. Field
  "Choose a password", button "Set password"; link "Go to sign in". Afterwards you are signed out, on the sign-in page.
  A link that is used, older than 7 days, replaced or of a removed vendor shows a message instead of the form.
- **Your company** (`#/portal`, vendors only): shows the details the company entered (read-only), then "Complete your
  profile" with "Address", "Tax ID", a "Trades" group of checkboxes (the same fixed list) and the button "Save profile".
  Any part may be left empty, saved and finished at a later sign-in. A message confirms the save.
  Below are three sections, "Insurance certificate", "W-9" and "Signed safety form", each with a file field
  ("Insurance certificate file", "W-9 file", "Signed safety form file") and a button "Upload". The insurance one also
  has "Expiry date". Files are PDF, JPG or PNG up to 10 MB; a past expiry date is accepted. Each section lists every
  uploaded version, newest first, marked "Current version" or "Earlier version"; the file name downloads it. The
  current version also shows "Waiting for review", "Approved" or "Rejected" (with "Reason: ..."); an earlier version
  shows its decision if it had one.
- **Review queue** (`#/review`, Admins and Reviewers): one card for each newest version waiting for a decision, oldest
  first, headed "<document> from <company name>". The file name downloads it, and "Open <company name>'s page" goes to
  the vendor. Buttons "Approve" and "Reject"; rejecting
  needs "Reason for rejecting (the vendor sees it)". Both ask for confirmation, and a decision cannot be changed. A
  message confirms it and the card goes. If someone else decided it, or a newer version arrived, a message says so and
  the queue is loaded again.
- **Team** (`#/team`, Admins only): each member shows name, email, role and "Password not set yet" when that applies,
  with a "Role" choice and the buttons "Save role", "Reset password link" and "Remove" (asks for confirmation). Below,
  "Add a team member" has "Name", "Email", "Role" (Reviewer or Admin) and the button "Add member". Adding, or "Reset
  password link", shows a "Password link" box with a "Copy link" button. No email is sent.
- **Set your password** (the password link, `#/set-password/<token>`): field "New password", button "Save password".
  Afterwards you are signed out and sign in with the new password. The link "Back to the app" leaves without saving.

When signed in, a side menu shows "Dashboard", "Vendors", "Review queue" and "Team" (Admins only) or,
for a vendor, only "Your company", then your name, role and company, and a "Sign out" button. On a narrow
screen press "Menu" to open it. Mistakes in a form are shown beside the field.

### Loading, errors and confirmations
A page that fetches something shows a loading line while it waits. If that fails it shows a plain message with a
"Try again" button (an invite link that can never work has no button). Saving, adding, removing, uploading, deciding
and creating a link are confirmed by a message at the top of the page or, for "Copy link", beside the button.

### Keyboard and phone
Tab moves through links, buttons and fields in reading order, and the focused one is outlined. The first Tab after
opening the app reaches "Skip to content". Enter sends a form; Space ticks a checkbox. Opening another page moves the
focus to its heading. On a narrow screen the side menu is above the page, behind "Menu".

## Vendor status
Worked out from what is saved; nobody can type or change it. The first that fits wins:

1. **Invited**: the vendor has not set a password yet.
2. **Expired**: the newest insurance certificate that was not rejected has an expiry date before today (UTC). It is
   still valid on the expiry day.
3. **Changes needed**: the newest version of any document was rejected.
4. **In progress**: address, tax ID, trades or one of the three documents is missing.
5. **Waiting for review**: everything is there, but not every newest document is approved.
6. **Approved**: everything is there and the newest version of all three documents is approved.

For "Changes needed" or "Approved", decide the documents on the Review queue. For "Expired", upload an insurance
certificate with a past expiry date.

## Test data
Sign up on the page or with `POST api/auth/signup` to make a new company and its first Admin. Use a new email each time to keep
test companies apart. For a Reviewer, add one on the Team page and open the password link. Add vendors on the Vendors
page or with `POST api/vendors`. For a vendor login, create an invite link on the vendor's page, open it and set a
password. A signed-in vendor sees only the "Your company" page.

The last Admin who has a password cannot be removed or made a Reviewer. There is no "forgot password" for someone
signed out: an Admin creates the link (on the Team page, or on the vendor's page for a vendor), so a company's only
Admin cannot recover a forgotten password.

## Endpoints
Paths are relative to the app's address. Bodies are JSON.

Every `POST` under `api/` needs the header `X-Requested-With: vendor-onboarding`, or it is refused with 403.

Sign up and sign in set the cookie `vendor_onboarding_session`, which lasts 7 days.

`<user>` below is `{"name": "...", "email": "...", "role": "admin|reviewer|vendor", "company": {"id": 1, "name": "..."}}`.

### GET / and GET static/...
No login needed. The web page and its style and script files.

### GET health
No login needed.

Response 200: `{"commit": "<running commit, or dev>"}`

### POST api/auth/signup
Request: `{"company_name": "Acme Build", "name": "Ada Admin", "email": "ada@example.test", "password": "<8 to 200 characters>"}`

- 201 `<user>`, and the person is signed in.
- 400 `{"error": "Check the marked fields and try again.", "fields": {"password": "..."}}`. Company name and name are
  required (up to 200 characters), the email must look like an address, the password has 8 to 200 characters.

The same email may sign up more than one company.

### POST api/auth/signin
Request: `{"email": "ada@example.test", "password": "<their password>"}`, plus `"company_id": 1` when asked.

- 200 `<user>`
- 401 `{"error": "..."}` wrong email or password
- 409 `{"error": "Choose which company to sign in to.", "companies": [{"id": 1, "name": "..."}]}` when the password
  fits accounts in more than one company. Send again with `company_id`.

### POST api/auth/signout
No body. Response 200 `{}`; the sign-in ends.

### GET api/auth/me
- 200 `<user>`
- 401 `{"error": "Please sign in to continue."}`

### POST api/auth/set-password
No login needed. Request: `{"token": "<the part of the link after #/set-password/>", "password": "<the new password>"}`

- 200 `{}`. The password is set, the person's earlier sign-ins end, and this browser is signed out.
- 400 `{"error": "...", "fields": {"password": "..."}}` password not 8 to 200 characters; the link is not used up.
- 400 `{"error": "..."}` the link is unknown, already used, older than 24 hours or replaced by a newer one.

### Team (Admins only; a Reviewer gets 403)
`<member>` is `{"id": 2, "name": "...", "email": "...", "role": "admin|reviewer", "has_password": false}`. `<link>` is
`#/set-password/<token>`, to be added to the app's address.

- GET api/team: 200 `{"users": [<member>]}`
- POST api/team with `{"name": "Rae", "email": "rae@example.test", "role": "reviewer"}`: 201
  `{"user": <member>, "link": "<link>"}`; 400 with `fields`; 409 with `fields.email` if the email is on the team.
- POST api/team/{id}/role with `{"role": "admin"}`: 200 `{"user": <member>}`
- POST api/team/{id}/remove with `{}`: 200 `{}`
- POST api/team/{id}/reset-link with `{}`: 200 `{"link": "<link>"}`

An id that is not on your company's team gives 404. Taking away the last Admin gives 409. All have `{"error": "..."}`.

### GET api/dashboard (Admin or Reviewer; a vendor gets 403, signed out 401)
200 `{"statuses": {"Invited": 2, "In progress": 0, "Waiting for review": 1, "Changes needed": 0, "Approved": 0,
"Expired": 0}, "waiting_for_review": 3, "expiring_soon": 1}`. `statuses` and `expiring_soon` count vendors;
`waiting_for_review` counts documents, as on the Review queue. Removed vendors are not counted.

### GET api/vendors (Admin or Reviewer; a vendor gets 403, signed out 401)
Query, all optional: `search` (up to 200 characters, part of the company or contact name, capitals ignored), `status`
(one of those under "Vendor status"), `trade` (the main trade or one the vendor chose), `expiring=soon` (the insurance
that counts expires from today to 30 days ahead, in UTC), `sort` (`company_name` by default, `contact_name`, `trade`,
`status`, `expires_on`), `order` (`asc` by default, or `desc`), `page` (from 1).

200 `{"vendors": [{"id": 3, "company_name": "Pipes Ltd", "contact_name": "Vic Vendor", "email": "vic@example.test",
"phone": "+1 555 0100", "trade": "Plumbing", "trades": [], "status": "Invited", "expires_on": null}], "total": 1,
"page": 1, "pages": 1}`. 25 vendors to a page. `expires_on` is that of the newest insurance certificate that was not
rejected; vendors without one come last when sorting by it. A value that is not allowed gives 400 `{"error": "..."}`.

### GET api/vendors/export.csv (Admin or Reviewer; a vendor gets 403, signed out 401)
Query: `search`, `status`, `trade`, `expiring`, `sort` and `order`, as for the list. There are no pages.

200: a CSV file (`vendors.csv`, UTF-8 with a byte order mark). The first row is `Company name, Contact name, Email,
Phone, Main trade, Trades, Address, Status, Insurance expiry date`, then one row for each vendor that fits, in the
list's order. The tax ID is not included. A value starting with `=`, `+`, `-`, `@`, a tab or a line break has an
apostrophe put in front, so a spreadsheet does not run it as a formula (this includes phone numbers such as
`'+1 555 0100`). A value that is not allowed gives 400 `{"error": "..."}`.

### POST api/vendors (Admins only; a Reviewer or vendor gets 403)
Request: `{"company_name": "Pipes Ltd", "contact_name": "Vic Vendor", "email": "vic@example.test", "phone": "+1 555 0100", "trade": "Plumbing"}`

`trade` is one of: Carpentry, Concrete, Drywall, Electrical, Excavation, Flooring, HVAC, Landscaping, Masonry,
Painting, Plumbing, Roofing, Steel, Other.

- 201 `{"vendor": {"id": 3, ...the five details}}`. Spaces around the details are removed. The change history records
  who added the vendor and when.
- 400 `{"error": "Check the marked fields and try again.", "fields": {"trade": "..."}}`. All five are required; names
  and phone have up to 200 characters.
- 409 `{"error": "...", "fields": {"email": "..."}}` your company already has a vendor with this email (capitals are
  ignored). Another company may use the same email.

### One vendor
- GET api/vendors/{id} (Admin or Reviewer): 200
  `{"vendor": {"id": 3, ...the five details, "address": "", "tax_id": "", "trades": [], "email_editable": true,
  "status": "Invited"}, "documents": [<document>], "history": [{"who": "Ada Admin", "what": "Added the vendor",
  "at": "<date and time>"}]}`. `status` is one of those under "Vendor status"; `<document>` is as under "Documents".
  Both lists are newest first and complete.
- POST api/vendors/{id} (Admin) with all five details, as for adding: 200 `{"vendor": {...}}`; 400 with `fields`; 409
  with `fields.email` if another vendor has the email, or if it is changed after the vendor has set a password. What
  changed is recorded in the history; saving without a change records nothing.
- POST api/vendors/{id}/remove (Admin) with `{}`: 200 `{}`. The records are kept, the vendor's sign-in and unused
  links stop working, and the email can be used for a new vendor.

A vendor that is removed, unknown or of another company gives 404 `{"error": "..."}`. A vendor login gets 403.

### Vendor password reset
- POST api/vendors/{id}/reset-link (Admin) with `{}`: 200 `{"link": "#/set-password/<token>"}`, to be added to the
  app's address. It works once, for 24 hours, and replaces the vendor's earlier reset link. It is used with
  POST api/auth/set-password. 409 `{"error": "..."}` if the vendor has not set a password yet (use an invite link);
  404 for a vendor that is removed, unknown or of another company; 403 for a Reviewer or vendor. Making the link and
  setting the new password are both recorded in the history.

### Invite links
- POST api/vendors/{id}/invite-link (Admin) with `{}`: 200 `{"link": "#/invite/<token>"}`, to be added to the app's
  address. It works once, for 7 days, and replaces the vendor's earlier link. 409 `{"error": "..."}` if the vendor has
  already set a password; 404 as above; 403 for a Reviewer or vendor. Recorded in the history.
- POST api/invite/check (no login) with `{"token": "<the part of the link after #/invite/>"}`: 200
  `{"company": "Acme Build", "company_name": "Pipes Ltd", "contact_name": "Vic Vendor", "email": "vic@example.test"}`.
  Does not use the link up.
- POST api/invite/accept (no login) with `{"token": "...", "password": "..."}`: 200 `{}`. The vendor can now sign in with
  that email and password; this browser is signed out. 400 with `fields.password` if the password is not 8 to 200
  characters (the link is not used up).
- Both give 400 `{"error": "..."}` for a link that is unknown, used, older than 7 days, replaced or of a removed vendor.

### Vendor profile (vendor logins only; an Admin or Reviewer gets 403)
It is always the signed-in vendor's own record; no id is sent.

`<profile>` is `{"company": "Acme Build", "company_name": "Pipes Ltd", "contact_name": "Vic Vendor",
"email": "vic@example.test", "phone": "+1 555 0100", "trade": "Plumbing", "address": "", "tax_id": "", "trades": []}`.

- GET api/portal/profile: 200 `{"profile": <profile>}`
- POST api/portal/profile with `{"address": "12 Main St", "tax_id": "12-3456789", "trades": ["Plumbing"]}`: 200
  `{"profile": <profile>}`. Send all three: one left out is saved as empty. Address has up to 500 characters and may
  have line breaks; tax ID up to 50 on one line; trades come from the list above. 400 with `fields` otherwise, and
  nothing is saved. What changed (not the values) is recorded in the history.

### Documents
`<document>` is `{"id": 5, "kind": "insurance|w9|safety", "file_name": "cert.pdf", "expires_on": "2027-05-01",
"uploaded_at": "<date and time>", "decision": null, "reason": null}`; `expires_on` is `null` except for insurance.
`decision` is `null`, `"approved"` or `"rejected"`; `reason` is set only when rejected.

- GET api/portal/documents (vendor only): 200 `{"documents": [<document>]}`, the vendor's own, newest first.
- POST api/portal/documents/{kind} (vendor only), `kind` being `insurance`, `w9` or `safety`. The body is a
  `multipart/form-data` form, not JSON: `file`, and for insurance `expires_on` as `YYYY-MM-DD`. 201
  `{"document": <document>}`; a new version is added and older ones are kept. 400 with `fields.file` (no file, empty,
  over 10 MB, or not a PDF, JPG or PNG by both name ending and content) or `fields.expires_on`; 404 for another kind.
  The upload is recorded in the history.
- GET api/documents/{id}/file (the company's Admin or Reviewer, or the vendor it belongs to): 200 the file, as a
  download. Anyone else signed in gets 404 `{"error": "This file was not found."}`; signed out gets 401.

### Review (Admin or Reviewer; a vendor gets 403, signed out 401)
- GET api/review-queue: 200 `{"documents": [{"id": 5, "kind": "w9", "file_name": "w9.pdf", "expires_on": null,
  "uploaded_at": "...", "vendor_id": 3, "company_name": "Pipes Ltd"}]}`, oldest first.
- POST api/documents/{id}/approve with `{}`: 200 `{"document": <document>}`.
- POST api/documents/{id}/reject with `{"reason": "The form is not signed."}`: 200 `{"document": <document>}`. 400
  with `fields.reason` if it is empty or over 500 characters; line breaks are allowed.
- Both give 409 `{"error": "..."}` if the document is already decided or is not the newest version, and 404 if it is
  unknown, of another company or of a removed vendor. The decision is recorded in the history.

## Errors
- Input that is missing or not valid: 400 `{"error": "Some details are missing or not valid. Check them and try again."}`
- Not signed in: 401. Signed in without the right role: 403. Both are `{"error": "..."}`.
- Unexpected fault: 500 `{"error": "Something went wrong. Please try again."}`
