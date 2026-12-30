# Vendor Onboarding: how to use it

The app is being built in steps. So far there are the sign-in and sign-up pages and an empty Dashboard.

## Pages
Open the app's address. Pages are chosen by the part after `#`. Signed out you land on `#/signin`; signed in, on
`#/dashboard`.

- **Sign in** (`#/signin`): fields "Email", "Password"; button "Sign in"; link "Create a company account". If the
  password fits accounts in more than one company, a "Company" choice appears: pick one and press "Sign in" again.
- **Create a company account** (`#/signup`): fields "Company name", "Your name", "Email", "Password"; button
  "Create account"; link "Sign in".
- **Dashboard** (`#/dashboard`): for now only an empty-state message.

When signed in, a side menu shows "Dashboard", your name, role and company, and a "Sign out" button. On a narrow
screen press "Menu" to open it. Mistakes in a form are shown beside the field.

## Test data
Sign up on the page or with `POST api/auth/signup` to make a new company and its first Admin. Use a new email each time to keep
test companies apart. There is no way yet to add Reviewers or Vendors.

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
Request: `{"company_name": "Acme Build", "name": "Ada Admin", "email": "ada@example.test", "password": "correct-horse-1"}`

- 201 `<user>`, and the person is signed in.
- 400 `{"error": "Check the marked fields and try again.", "fields": {"password": "..."}}`. Company name and name are
  required (up to 200 characters), the email must look like an address, the password has 8 to 200 characters.

The same email may sign up more than one company.

### POST api/auth/signin
Request: `{"email": "ada@example.test", "password": "correct-horse-1"}`, plus `"company_id": 1` when asked.

- 200 `<user>`
- 401 `{"error": "..."}` wrong email or password
- 409 `{"error": "Choose which company to sign in to.", "companies": [{"id": 1, "name": "..."}]}` when the password
  fits accounts in more than one company. Send again with `company_id`.

### POST api/auth/signout
No body. Response 200 `{}`; the sign-in ends.

### GET api/auth/me
- 200 `<user>`
- 401 `{"error": "Please sign in to continue."}`

## Errors
- Input that is missing or not valid: 400 `{"error": "Some details are missing or not valid. Check them and try again."}`
- Not signed in: 401. Signed in without the right role: 403. Both are `{"error": "..."}`.
- Unexpected fault: 500 `{"error": "Something went wrong. Please try again."}`
