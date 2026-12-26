# Explainable Allocation Engine

`khidmat/allocation.py` implements a transparent, deterministic, fairness-checked matching engine that assists welfare operators without making autonomous eligibility or denial decisions.

## Eligibility Pre-Filters (Hard Blocks)
A donation batch is excluded from matching if ANY of the following hold:
- `status` is not `Available` or `Partially Allocated`.
- `quantity <= 0`.
- `expires_at` is in the past (food-safety block).
- `category` does not match the request category.

## Scoring Formula (0–100 Points)

| Factor | Max Points | Rule |
|---|---|---|
| Urgency (self-reported) | 30 | Standard (1) = 10.0 · Urgent (2) = 20.0 · Critical (3) = 30.0 |
| Waiting Time | 20 | `min(20, hours_waiting * 0.5)` — prevents starvation of older requests |
| Household Need | 10 | 1–2 members = 3.5 · 3–4 = 5.5 · 5–6 = 8.0 · 7+ = 10.0 |
| Category Match | 15 | Exact compatible category = 15.0 (mismatches excluded) |
| Karachi Area Proximity | 15 | Exact town = 15.0 · Adjacent zone = 9.75 · City-wide (`Karachi`) = 7.5 · Cross-town = 3.0 |
| FEFO Expiry Urgency | 10 | <=6h = 10.0 · <=24h = 8.0 · <=72h = 5.0 · >72h = 3.0 · Non-perishable = 2.0 |

## Tie-Breaking & Partial Fulfillment
- Requests are ordered by `(-priority_subtotal, -urgency, -household_size, id)`.
- Candidate donations for a request are ordered by `(-score, full_before_partial, -fefo_expiry, least_excess_stock, id)`.
- When no single batch covers the remaining need, the engine recommends a **Partial Fulfillment** (`fulfillment_type: "partial"`) up to `min(remaining_need, available_stock)`.
- Hypothetical stock is decremented in-memory during recommendation generation so the same units are never double-recommended across concurrent rows.
- When an admin approves an allocation, SQLite executes `BEGIN IMMEDIATE` and an atomic `UPDATE donations SET quantity = quantity - ? WHERE id = ? AND quantity >= ?` so stock can never drop below zero.

## Fairness & Protected Attributes
The engine uses **only** urgency, waiting time, household size, category compatibility, geographic proximity, stock availability, and expiry time. Religion, ethnicity, gender, caste, political affiliation, or name text are never inspected or scored. This invariant is verified by `test_fairness_invariant_ignores_identity_markers` in `tests/test_unit.py`.

## Duplicate Request Detection
Open requests are screened using normalized token Jaccard similarity (English, Roman Urdu, and Urdu stopwords removed) boosted slightly when same owner + same area + same category match. Exact same-owner open duplicates are blocked (`400`); fuzzy matches flag `duplicate_of` for manual human admin review.

## Limitations & Human Oversight
- Urgency is initially self-reported and must be confirmed by operators.
- Zone adjacency is a static town-level graph, not live traffic travel time.
- Operators always retain override authority via the **Manual Allocation Override** form and **Review** modal.
