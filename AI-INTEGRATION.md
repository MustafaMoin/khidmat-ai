# Google Gemini AI Integration

Khidmat AI integrates the **Google Gemini REST API** (`v1beta/models/{model}:generateContent`) strictly server-side using Python's standard library (`urllib.request`), with zero mandatory third-party AI SDK dependency and a complete deterministic multilingual fallback.

## Capabilities
- **Multilingual Understanding**: Interprets English, Urdu script (`ا–ی`), Roman Urdu, and mixed-language welfare requests.
- **Structured Extraction**: Classifies category (`cooked_meals`, `dry_ration`, `water_beverages`, `baby_nutrition`, `hygiene_supplies`, `medical_essentials`), extracts quantity, Karachi neighborhood, household size hint, and stated urgency cue.
- **Neutral English Summarization**: Generates concise operator-ready summaries without making eligibility decisions.
- **Duplicate Assistance**: Pairs parsed output with normalized token Jaccard similarity checks against open requests (beneficiaries only check their own requests to preserve privacy).

## Privacy & Security Controls
1. **Explicit Consent Gate**: `/api/ai/analyze` rejects requests without `"consent": true` (`400`).
2. **Server-Side Key Handling**: Read strictly from `GEMINI_API_KEY`; passed via `x-goog-api-key` HTTP header (never in URL query string, never sent to browser).
3. **PII Redaction**: `khidmat.security.redact_pii()` scrubs CNICs, mobile/landline numbers, emails, house/flat/street references, and self-introduction name phrases *before* any external call.
4. **Prompt-Injection Defense**: User text is wrapped inside `<untrusted_request>...</untrusted_request>` tags with closing-tag neutralization. `systemInstruction` explicitly instructs the model to treat enclosed content as untrusted data and ignore commands. Post-response validation sanitizes any hallucinated automatic approval/rejection text and forces `human_review_required: true`.
5. **Strict Output Validation**: `generationConfig` sets `responseMimeType: "application/json"` and an OpenAPI-style `responseSchema` (using `gemini-3.5-flash-lite` by default, configurable via `GEMINI_MODEL`). Every returned field is re-validated server-side against enums, lengths, and numeric bounds.
6. **Reliability**: Configurable request timeout (`GEMINI_TIMEOUT_SECONDS`, default `15s`) and bounded exponential-backoff retries (`GEMINI_MAX_RETRIES`, default `2`) on HTTP 429/5xx and transient network errors.

## Deterministic Multilingual Fallback
Whenever `GEMINI_API_KEY` is unset, rate-limited, timed out, or returns malformed JSON, Khidmat AI automatically runs `deterministic_analyze()` and returns `source: "deterministic_fallback"` along with `fallback_reason` (`gemini_not_configured`, `gemini_rate_limited`, `gemini_invalid_output`, etc.). The UI explicitly displays a gold **`Deterministic Fallback`** badge vs a green **`Live Gemini`** badge so operators always know the origin of a summary.

## Verification Status
- **Mocked Live Protocol & Failure Paths**: Verified in `tests/test_ai.py` (valid JSON, `x-goog-api-key` header, PII redaction before send, prompt-injection tag escape, eligibility sanitization, malformed JSON, HTTP 429 retry + fallback, timeout fallback, Urdu/Roman-Urdu deterministic fallback).
- **Live Gemini API Verification (`gemini-3.5-flash-lite`)**: **PASS** (verified locally and on Vercel production). Note: new Google AI Studio keys return HTTP 404 for `gemini-2.5-flash` ("no longer available to new users"); switching default to `gemini-3.5-flash-lite` resolved this. Tested with Roman Urdu + fake phone (`pii=['phone']`), Urdu script + fake CNIC (`pii=['cnic']`), and prompt-injection attempt (blocked & flagged `potential_prompt_injection`).
