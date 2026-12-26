> **December 27 release update** — Vercel production now runs on Neon PostgreSQL with private admin access and fixture accounts disabled. Earlier preview details below are historical. The delivery endpoint requires the recipient’s `handover_code`. See the [current walkthrough](demo/Khidmat-AI-Karachi.mp4) and [README](README.md).

# Khidmat AI — Hackathon Demonstration Package

*(All data shown in demonstrations is strictly synthetic and clearly labeled `SYNTHETIC DEMO`.)*

## 60-Second Elevator Pitch
Every day across Karachi, generous kitchens and donors offer fresh meals while families in Korangi, Lyari, and Orangi Town wait for help — yet fragmented phone logs and spreadsheets lead to expired food, duplicated requests, and opaque dispatch decisions. **Khidmat AI** unites beneficiaries, donors, field volunteers, and welfare operators in one calm, human-supervised platform. Families submit requests in **English, Roman Urdu, or full RTL Urdu** with privacy-first AI summarization that redacts CNICs and phone numbers before processing. A transparent, deterministic allocation engine scores urgency, waiting time, household size, Karachi town proximity, and **FEFO food expiry** — recommending matches while **always requiring human approval**. Donors track anonymized impact, volunteers follow verified pickup-to-delivery steps, and operators see real-time bottlenecks and audit logs.

---

## 2–3 Minute Live Demo Script

- **0:00–0:20 — Problem & Mission (`01-login-desktop.png`, `02-login-urdu-rtl.png`)**
  Show the editorial sign-in screen. Switch the top-right language picker to **اردو** to show true right-to-left localization, then switch back to English and sign in as `admin` (`Demo12345!`).
- **0:20–0:50 — Operations Command Center (`03-admin-overview-desktop.png`)**
  Highlight the gold **Synthetic Demo Mode** disclosure banner, expired-batch food-safety alert (`DON-1006` automatically blocked), 7-day trend chart, fulfillment pipeline, inventory by category, and recent audit entries.
- **0:50–1:25 — Explainable Allocation Review (`04-admin-allocation-desktop.png`)**
  Open **Allocation Review**. Point to `REQ-1001 ← DON-1001` (Score **83/100**): show all 6 transparent factors (Urgency 30/30, Wait 4.5/20, Household 8/10, Category 15/15, Exact Area 15/15, FEFO Expiry 10/10). Note: zero protected attributes used; click **Approve & Dispatch** to record human approval and assign volunteer Bilal Q.
- **1:25–1:50 — Multilingual Beneficiary & Privacy-First AI (`09-beneficiary-urdu-rtl.png`)**
  Sign in as `beneficiary`, open **Submit Request**, enter a Roman Urdu request containing a synthetic phone number (e.g. `0300-1234567`). Tick explicit consent and click **Understand with AI**. Show the structured summary card, auto-populated category/quantity/household fields, **`PII Redacted: phone`** badge, and honest **`Deterministic Fallback`** / **`Live Gemini`** indicator. Switch to **اردو** to show RTL request tracking with handover code.
- **1:50–2:15 — Volunteer Field Workflow (`11-volunteer-tasks-desktop.png`)**
  Sign in as `volunteer`. Walk through **Confirm Pickup -> Start Transit -> Mark Delivered** (or click **Report Issue** to show exception handling), highlighting the handover code and safe state-transition enforcement.
- **2:15–2:40 — Donor Privacy & Analytics (`08-donor-portal-desktop.png`, `06-admin-analytics-desktop.png`)**
  Sign in as `donor` to confirm updated delivered counts and **anonymized area tags only** (no beneficiary identity exposed). Close on Admin **Impact Analytics** + **Export Audit CSV**.

---

## Scene-by-Scene Video Recording Storyboard

| Scene | Duration | Visual | On-Screen Caption |
|---|---|---|---|
| 1 | 15s | Auth screen EN -> Urdu RTL toggle | "Khidmat AI — Dignified welfare ops for Karachi" |
| 2 | 25s | Admin Overview + charts + expired alert | "Real DB metrics · Expired food auto-blocked" |
| 3 | 30s | Allocation Review 6-factor score card + approve | "Explainable 0–100 scoring · Always human-approved" |
| 4 | 30s | Beneficiary form + consent + AI triage + PII badge | "English / Roman Urdu / RTL Urdu · PII redacted" |
| 5 | 25s | Volunteer task pickup -> transit -> delivered | "Verified chain of custody with handover codes" |
| 6 | 25s | Donor anonymized impact + Audit CSV | "Zero beneficiary PII leaked · Full audit trail" |

---

## Judge Q&A (Accurate Technical Answers)

1. **Q: Does AI decide who gets food or deny people?**
   *A:* Never. Allocation uses deterministic, auditable math (urgency, waiting time, household size, category, area proximity, FEFO expiry). Gemini is strictly an optional consented summarization/triage helper. Operators always approve or review decisions with recorded reasons.
2. **Q: What happens if a Gemini API key isn't available or Gemini goes down?**
   *A:* The app degrades seamlessly to a deterministic English/Roman-Urdu/Urdu parser, labels the output `Deterministic Fallback`, and never blocks core welfare operations.
3. **Q: How do you protect vulnerable beneficiaries' privacy?**
   *A:* Zero CNIC/phone/address fields are required; regex redaction scrubs accidental PII before AI egress; donors receive only anonymized area/quantity confirmations; volunteers see only operational task fields; sessions are hashed in SQLite.
4. **Q: How do you prevent double-allocating limited food stock?**
   *A:* SQLite `BEGIN IMMEDIATE` transactions paired with atomic conditional `UPDATE donations SET quantity = quantity - ? WHERE id = ? AND quantity >= ?` and unique idempotency keys (verified via multi-threaded race test).
5. **Q: Is this officially affiliated with Saylani Welfare?**
   *A:* No. It is an independent community prototype inspired by operational challenges in Karachi welfare distribution.
6. **Q: What are the key next steps for real-world pilot deployment?**
   *A:* Provision PostgreSQL for multi-region scale, integrate SMS/WhatsApp handover notifications with verified partner organizations, run an independent security review, conduct live Gemini API evaluation on consented synthetic transcripts, and run accessibility testing with Urdu screen-reader users.

## Recorded Demo Video (Actual Working Application)
A real captioned 1280×720 H.264 MP4 walkthrough recorded directly from the running Khidmat AI application (using synthetic demonstration data) is included at:
- **`demo/khidmat-ai-demo.mp4`** (38.2 seconds, 15 live Chromium scenes, ~0.88 MB, `yuv420p`, `+faststart`, no fabricated mockups)

To add live voiceover or re-record longer narrated takes at `1920×1080`, run OBS Studio, Windows Xbox Game Bar (`Win+G`), or Loom while serving:
```powershell
$env:DEMO_MODE="1"
python app.py
```
Follow the storyboard above and use only synthetic demo records.
