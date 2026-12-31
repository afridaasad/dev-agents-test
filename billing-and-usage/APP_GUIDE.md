# Billing and Usage: app guide

## Start
From the `billing-and-usage/` folder: `python -m uvicorn app:app`, with `DATABASE_URL` and `DB_SCHEMA` set.

## Pages
- Home (the app's front address): the product name and logo, a sidebar with a **Home** link, and the
  heading "Welcome to Billing and Usage". No sign-in yet.

## Endpoints
- `GET health` (no login). Response: `{"commit": "dev"}`, or the contents of the file `COMMIT`.

## Test data
None yet: there are no accounts or records to set up.
