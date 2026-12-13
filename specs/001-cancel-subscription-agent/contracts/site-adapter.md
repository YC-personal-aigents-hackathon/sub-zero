# Contract: Site Adapter

One adapter per domain; all share this interface so real sites can be added later.

| Member | Purpose |
|---|---|
| `domain` | Registered domain, used by policy P4 |
| `start_url` | Where the cancel flow begins |
| `login(browser, vault_ref)` | Sign in using vault placeholders only |
| `billing_url` | Page reloaded by verification |
| `renewal_state(page_text) -> {off: bool, renewal_date: str|None}` | Parsed by code, no model |
| `classify(element) -> kind` | Optional hints: `offer`, `cancel`, `confirm_cancel`, `pay`, `other` |

Mock sites expose stable `data-testid` attributes for the renewal state and for offer prices, so verification and price parsing do not depend on wording.
