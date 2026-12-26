# Product Requirements Document (PRD)

## Problem Statement
Grassroots and large-scale welfare operations in Karachi coordinate food, rations, drinking water, baby nutrition, and hygiene supplies across disconnected phone calls, messaging groups, and paper logs. This causes delayed responses for urgent households, spoiled cooked meals (expired stock), accidental duplicate requests, uneven dispatch across neighborhoods, and poor auditability.

## Target Users & Personas
1. **Welfare Operations Admin**: Reviews requests, resolves duplicates, verifies food safety, approves AI-assisted allocation recommendations, dispatches volunteers, handles exceptions, monitors real metrics, and manages user roles.
2. **Food / Resource Donor**: Offers meals, dry ration, water, or essential kits with safety/expiry metadata and tracks anonymized fulfillment impact.
3. **Beneficiary (Household Member)**: Submits dignified assistance requests in English, Roman Urdu, or Urdu (RTL) with minimal personal data, tracks status, and reads clear decision explanations.
4. **Field Volunteer**: Receives assigned pickups with handover codes and handling notes, updates delivery steps sequentially, and reports operational exceptions.

## Release Scope (Implemented)
- Authentication (sign in, logout, password strength, lockout, password rotation), self-registration (`donor`, `beneficiary`, `volunteer`), and admin account provisioning.
- Multi-category inventory (`cooked_meals`, `dry_ration`, `water_beverages`, `baby_nutrition`, `hygiene_supplies`, `medical_essentials`).
- Food-safety enforcement blocking expired or invalid cooked-meal windows.
- Explainable deterministic allocation engine with FEFO expiry, Karachi zone proximity, partial fulfillment, and atomic concurrency protection.
- Human-in-the-loop request review and allocation approval (AI never autonomously denies aid).
- Strict delivery lifecycle (`Assigned -> Pickup Confirmed -> In Transit -> Delivered`) plus exception reporting (`Failed`), volunteer reassignment, and cancel/restock workflow.
- Consented, PII-redacted Google Gemini REST triage with EN/Urdu/Roman-Urdu deterministic fallback.
- Real database-derived analytics, audit trail, and formula-safe CSV export.
- Responsive UI verified from `360×800` mobile to `1920×1080` desktop with full Urdu RTL support.

## Out of Scope (Future Roadmap)
- Live SMS/WhatsApp dispatch gateways.
- Turn-by-turn GPS routing and offline-first mobile native apps.
- Cold-chain IoT temperature telemetry.
- External identity verification (NADRA) — intentionally avoided to minimize sensitive PII collection.
