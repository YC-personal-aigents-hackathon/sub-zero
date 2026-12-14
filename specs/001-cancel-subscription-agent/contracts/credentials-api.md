# Subscription credentials API

The dashboard opens `{DASHBOARD_URL}/subscriptions/{id}` and uses the agent API for the form. `DASHBOARD_URL` defaults to `http://localhost:3000` and should be the public HTTPS dashboard origin when hosted. Set `DASHBOARD_ORIGIN` to override the agent's CORS origin.

## Authorization

A secure link contains a subscription-scoped token in its `#login_token=…` fragment. Read the fragment client-side and send `Authorization: Bearer <login_token>` to the three endpoints below. Keep the token out of query parameters, telemetry, and form fields. A subscription ID or chat user ID alone grants no access to these endpoints. A valid signed link opens login settings even in a browser with a different dashboard ledger.

The first successful Track response supplies the signed link. A signed Photon request or an authenticated `/web/chat` session that owns the subscription can get a fresh copy by repeating Track with price and cap. Raw `/chat` callers can use their original link. When the dashboard uses raw `/chat` or `/approve` to cancel with a saved login, it must send the same subscription bearer token. Those requests keep their existing JSON shapes.

## GET /subscriptions/{id}

Returns `200` with the subscription and its saved login status.

```json
{
  "id": "subscription-uuid",
  "service": "IronGym",
  "monthly_price": 40,
  "cap": 20,
  "status": "active",
  "site_url": "https://example.com",
  "login_username": "member@example.com",
  "has_credentials": true,
  "credentials_updated_at": "2026-12-14T00:00:00+00:00"
}
```

The site, username, and timestamp are nullable. Show an empty password field when editing an existing login.

## PUT /subscriptions/{id}/credentials

Send a JSON body from a dedicated form with `Content-Type: application/json`.

```json
{
  "site_url": "https://example.com",
  "username": "member@example.com",
  "password": "<user-entered value>"
}
```

Omit `site_url` to reuse the saved origin or use the subscription's default site. The API stores the normalized origin. Use HTTPS, with loopback HTTP supported for local mock sites. The username and password are required. Username length is at most 254 characters and password length is at most 1,024 characters. A PUT replaces the saved login.

```json
{
  "has_credentials": true,
  "login_username": "member@example.com",
  "credentials_updated_at": "2026-12-14T00:00:00+00:00"
}
```

## DELETE /subscriptions/{id}/credentials

Returns `204` with an empty body. The credential is removed from Notte and the next GET returns `has_credentials: false` with null login metadata. Repeating the DELETE is safe.

## Errors and ledger

Validation errors return `400` with fixed text. A missing or mismatched bearer token on an existing subscription returns `403`. An unknown subscription returns `404`. Vault failures return `502` with a fixed description.

`GET /ledger` retains its original public shape and omits all login metadata. It remains readable without authentication for the demo dashboard. Use the signed `GET /subscriptions/{id}` endpoint to read login metadata. Migration `0003_subscription_credentials.sql` limits direct dashboard reads of `subscriptions` to the original columns.

## Password handling in the dashboard

Use a password input and submit directly to PUT. Keep the password out of chat, browser storage, application events, and diagnostics. Clear the field after submission. The API intercepts labelled passwords in chat before parsing or storage. The dashboard must also intercept these messages before publishing entered text to the visible transcript or writing it to session storage. It can show the same secure-link reply without displaying the original text. This matters because the existing chat component publishes and persists user text before the API response arrives.
