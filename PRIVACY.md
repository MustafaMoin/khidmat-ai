# Privacy & Data Protection

Khidmat AI follows data minimization and dignity-first design principles for vulnerable communities.

## Data Minimization
- No CNIC, passport, bank details, biometric data, religion, ethnicity, gender, or political affiliation fields exist in the schema.
- Beneficiary requests capture only general Karachi neighborhood (e.g., `Korangi`, `Lyari`), resource category, quantity, household size, urgency, and optional context notes.
- Users are explicitly instructed not to enter phone numbers, CNICs, or street/house addresses.

## Cross-Role Privacy Shielding
- **Donors** see ONLY anonymized delivery updates (`delivery_ref`, donation ref, category, general area, quantity, status, timestamp) — never beneficiary usernames, IDs, descriptions, or household details.
- **Volunteers** see ONLY operational task fields for their own assigned deliveries (pickup/dropoff general area, pickup window, handling notes, handover code) — never unrelated requests or donor account profiles.
- **Beneficiaries** see ONLY their own requests, status timelines, recorded decision explanations, and active handover codes.

## AI Processing Safeguards
- AI analysis is strictly **opt-in** and requires explicit `consent: true` on every call.
- Before text leaves the server for Google Gemini, `khidmat.security.redact_pii()` replaces Pakistani CNICs (`XXXXX-XXXXXXX-X`), mobile/landline numbers (`+92...`, `03XX-...`), email addresses, street/house/flat numbers, and self-introduction name phrases (`My name is ...`, `Mera naam ...`).
- When Gemini is unconfigured, requests are processed locally via the deterministic fallback with zero external transmission.

## Demonstration Data Policy
All preloaded records created by `SEED_DEMO_DATA=1` are flagged `is_demo = 1`, displayed with clean **`Demo`** badges, and disclosed via the top preview banner. No real beneficiary records appear in code, tests, screenshots, or documentation.
