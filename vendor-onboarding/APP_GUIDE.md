# Vendor Onboarding: how to use it

The app is being built in steps. So far there are no pages, sign-up or test data.

## Endpoints

### GET health
No login needed.

Response 200: `{"commit": "<running commit, or dev>"}`

## Errors
- Input that is missing or not valid: 400 `{"error": "Some details are missing or not valid. Check them and try again."}`
- Unexpected fault: 500 `{"error": "Something went wrong. Please try again."}`
