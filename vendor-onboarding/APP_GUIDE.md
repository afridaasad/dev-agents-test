# Vendor Onboarding: how to use it

The app is being built in steps. So far there are no pages; sign-up and sign-in work through the endpoints below.

## Test data
Sign up with `POST api/auth/signup` to make a new company and its first Admin. Use a new email each time to keep
test companies apart. There is no way yet to add Reviewers or Vendors.

## Endpoints
Paths are relative to the app's address. Bodies are JSON.

Every `POST` under `api/` needs the header `X-Requested-With: vendor-onboarding`, or it is refused with 403.

Sign up and sign in set the cookie `vendor_onboarding_session`, which lasts 7 days.

`<user>` below is `{"name": "...", "email": "...", "role": "admin|reviewer|vendor", "company": {"id": 1, "name": "..."}}`.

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
