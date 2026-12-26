# Contributing to Khidmat AI

Thank you for contributing to humane, transparent welfare coordination technology!

## Development Workflow
1. Fork the repository and create a feature branch from `main`.
2. Make changes cleanly while preserving:
   - Zero mandatory third-party runtime dependencies in `khidmat/`.
   - Strict CSP compliance (no inline `<script>`, `<style>`, `onclick=`, or `style="..."` attributes).
   - Human-in-the-loop oversight (AI must never autonomously deny assistance).
   - Data minimization and role-based privacy shielding.
3. Run all checks before submitting a PR:
   ```bash
   python -m compileall -q app.py test_flow.py test_browser.py khidmat tests
   node --check static/js/app.js
   python test_flow.py
   python -O test_flow.py
   python test_browser.py
   ```
4. Never commit `.env` files, API keys, passwords, SQLite databases, or real beneficiary data.

## Code Guidelines
- Use parameterized SQL queries exclusively.
- Add unit, integration, or security tests for new business rules or API endpoints.
- Update the matching Markdown documentation when changing APIs, schema, or scoring weights.
