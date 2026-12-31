# Billing and Usage: app guide

## Start
From the `billing-and-usage/` folder: `python -m uvicorn app:app`, with `DATABASE_URL` and `DB_SCHEMA` set.

## Pages
All are on the app's front address. The part after `#` picks the page.
- **Sign in** (shown when signed out): fields **Email** and **Password**, button **Sign in**, link
  **Create an owner account**.
- **Create account** (`#/signup`): fields **Email** and **Password** (8 to 200 characters), button
  **Create account**, link **Go to sign in**. Creating an account signs you in.
- **Home** (signed in): a sidebar with the logo, a **Home** link, your email and a **Sign out** button,
  and the heading "Welcome to Billing and Usage". Owners also have a **History** link.
- **History** (`#/history`, owners only): who did what and when (times in UTC), newest first. A table with
  columns **When**, **Who**, **Action** and **What** (cards on a narrow screen), a **Search** box (matches who,
  action or what, any letter case) and an **Action** filter: All actions, Added, Changed, Cancelled, Deleted.
  Nothing writes entries yet, so it says "Nothing has happened yet".

A sign-in lasts 30 days, or until you sign out.

## Endpoints
Every `POST` must send JSON (`Content-Type: application/json`). A refusal answers `{"detail": "<message>"}`.
The sign-in is kept in the cookie `billing_session`.
- `GET health` (no login). Response: `{"commit": "dev"}`, or the contents of the file `COMMIT`.
- `POST api/signup` with `{"email", "password"}`: 201 `{"email", "role": "owner"}`. 400 for a bad email or
  password length, 409 if the email already has an account.
- `POST api/signin` with `{"email", "password"}`: 200 `{"email", "role"}`. 401 if either is wrong.
- `POST api/signout` with `{}`: 200 `{"signed_out": true}`.
- `GET api/me`: 200 `{"email", "role"}`, or 401 when not signed in.
- `GET api/history?search=&action=` (owner only; both optional): 200
  `{"entries": [{"at", "who", "action", "what"}]}`, newest first, `at` in UTC. 401 when not signed in,
  403 for a customer admin. History cannot be written or removed through any address.

## Test data
Create an owner on the **Create account** page or with `POST api/signup`, using any email that has no
account yet. Each owner is separate. There are no other records yet.
