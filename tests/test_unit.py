"""Unit tests: validation, food safety, security helpers, allocation scoring, fairness, duplicates."""

from __future__ import annotations

import hashlib
import secrets
import unittest
from datetime import timedelta

from khidmat.allocation import (
    detect_potential_duplicates,
    generate_recommendations,
    score_match_pair,
)
from pathlib import Path
import tempfile

from khidmat.config import DELIVERY_TRANSITIONS, load_dotenv_file
from khidmat.security import (
    hash_password,
    redact_pii,
    validate_password_strength,
    verify_password,
)
from khidmat.validation import (
    ValidationError,
    clean_int,
    clean_text,
    clean_username,
    csv_safe_cell,
    iso_utc,
    now_utc,
    validate_food_safety,
)


class ValidationTests(unittest.TestCase):
    def test_clean_int_rejects_bad_types(self):
        for bad in (True, False, 1.5, 0, -1, 10001, "abc", "", None):
            with self.assertRaises(ValidationError):
                clean_int(bad, "quantity", minimum=1, maximum=10000)
        self.assertEqual(clean_int("42", "quantity"), 42)
        self.assertEqual(clean_int(7, "quantity"), 7)

    def test_clean_text_strips_control_chars(self):
        self.assertEqual(clean_text("  Hello\x00  World  ", 50, "desc"), "Hello World")
        with self.assertRaises(ValidationError):
            clean_text("   ", 50, "desc")
        with self.assertRaises(ValidationError):
            clean_text(None, 50, "desc")

    def test_username_policy(self):
        self.assertEqual(clean_username("  Bilal_KHI.1 "), "bilal_khi.1")
        self.assertEqual(clean_username("MustafaMoin67@gmail.com"), "mustafamoin67@gmail.com")
        for bad in ("ab", "has space", "../admin", "bad@@mail.com", "a" * 40):
            with self.assertRaises(ValidationError):
                clean_username(bad)

    def test_food_safety_blocks_expired_and_invalid_windows(self):
        now = now_utc()
        # Expired donation rejected.
        with self.assertRaises(ValidationError):
            validate_food_safety("cooked_meals", iso_utc(now - timedelta(hours=10)), iso_utc(now - timedelta(hours=1)))
        # Expiry before preparation rejected.
        with self.assertRaises(ValidationError):
            validate_food_safety("dry_ration", iso_utc(now - timedelta(hours=1)), iso_utc(now - timedelta(hours=2)))
        # Future preparation rejected.
        with self.assertRaises(ValidationError):
            validate_food_safety("cooked_meals", iso_utc(now + timedelta(hours=3)), iso_utc(now + timedelta(hours=6)))
        # Cooked meal window > 48h rejected.
        with self.assertRaises(ValidationError):
            validate_food_safety("cooked_meals", iso_utc(now - timedelta(hours=1)), iso_utc(now + timedelta(hours=60)))
        # Valid cooked meal accepted.
        p, e = validate_food_safety("cooked_meals", iso_utc(now - timedelta(hours=1)), iso_utc(now + timedelta(hours=5)))
        self.assertIsNotNone(p)
        self.assertIsNotNone(e)

    def test_dotenv_loader_respects_existing_env(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                '# comment\nKHIDMAT_TEST_A=from_file\nKHIDMAT_TEST_B="quoted value"\nKHIDMAT_TEST_C=keep_me\n',
                encoding="utf-8",
            )
            old_b = os.environ.get("KHIDMAT_TEST_B")
            os.environ["KHIDMAT_TEST_C"] = "already_set"
            try:
                loaded = load_dotenv_file(env_file)
                self.assertIn("KHIDMAT_TEST_A", loaded)
                self.assertEqual(os.environ.get("KHIDMAT_TEST_A"), "from_file")
                self.assertEqual(os.environ.get("KHIDMAT_TEST_B"), "quoted value")
                self.assertEqual(os.environ.get("KHIDMAT_TEST_C"), "already_set")
            finally:
                for k in ("KHIDMAT_TEST_A", "KHIDMAT_TEST_B", "KHIDMAT_TEST_C"):
                    os.environ.pop(k, None)
                if old_b is not None:
                    os.environ["KHIDMAT_TEST_B"] = old_b

    def test_csv_formula_injection_neutralized(self):
        for payload in ("=CMD|' /C calc'!A0", "+1+1", "-2+3", "@SUM(1,2)"):
            self.assertTrue(csv_safe_cell(payload).startswith("'"))
        self.assertEqual(csv_safe_cell("normal text"), "normal text")


class SecurityHelperTests(unittest.TestCase):
    def test_password_hashing_and_legacy_migration(self):
        pw = "Strong!Pass2026"
        h = hash_password(pw, iterations=120_000)
        ok, needs_rehash = verify_password(pw, h)
        self.assertTrue(ok)
        self.assertTrue(needs_rehash)
        self.assertFalse(verify_password("Wrong!Pass2026", h)[0])

        # Legacy V5 salt:hex format verified and flagged for rehash.
        salt = secrets.token_hex(16)
        legacy = salt + ":" + hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 210_000).hex()
        ok_leg, rehash_leg = verify_password(pw, legacy)
        self.assertTrue(ok_leg)
        self.assertTrue(rehash_leg)

    def test_password_strength_policy(self):
        for weak in ("short", "password123", "alllowercaseletters", "1234567890123"):
            with self.assertRaises(ValueError):
                validate_password_strength(weak)
        self.assertEqual(validate_password_strength("mustafa123"), "mustafa123")
        self.assertEqual(validate_password_strength("Karachi!Aid9"), "Karachi!Aid9")

    def test_pii_redaction_pakistani_formats(self):
        raw = "My name is Ali Khan, CNIC 42101-1234567-1, phone 0300-1234567, email ali@example.org, House No 12B Korangi"
        cleaned, found = redact_pii(raw)
        self.assertNotIn("42101-1234567-1", cleaned)
        self.assertNotIn("0300-1234567", cleaned)
        self.assertNotIn("ali@example.org", cleaned)
        self.assertNotIn("House No 12B", cleaned)
        self.assertNotIn("Ali Khan", cleaned)
        for key in ("cnic", "phone", "email", "address", "name"):
            self.assertIn(key, found)


class AllocationAndFairnessTests(unittest.TestCase):
    def _sample_req(self, **over):
        base = {
            "id": 1,
            "ref_code": "REQ-1001",
            "owner": 10,
            "description": "Cooked meal boxes for household",
            "category": "cooked_meals",
            "unit": "meals",
            "area": "Korangi",
            "quantity": 10,
            "quantity_allocated": 0,
            "household_size": 5,
            "urgency": 2,
            "status": "Approved",
            "created_at": iso_utc(now_utc() - timedelta(hours=10)),
        }
        base.update(over)
        return base

    def _sample_don(self, **over):
        base = {
            "id": 1,
            "ref_code": "DON-1001",
            "description": "Fresh meal trays",
            "category": "cooked_meals",
            "unit": "meals",
            "area": "Korangi",
            "quantity": 15,
            "status": "Available",
            "expires_at": iso_utc(now_utc() + timedelta(hours=4)),
        }
        base.update(over)
        return base

    def test_blocks_expired_and_category_mismatch(self):
        req = self._sample_req(category="dry_ration")
        don_meals = self._sample_don(category="cooked_meals")
        self.assertIsNone(score_match_pair(req, don_meals, 15))

        don_exp = self._sample_don(category="dry_ration", expires_at=iso_utc(now_utc() - timedelta(minutes=5)))
        self.assertIsNone(score_match_pair(req, don_exp, 15))

    def test_fefo_and_area_proximity_ranking(self):
        req = self._sample_req(area="Korangi", quantity=5)
        don_soon = self._sample_don(id=1, area="Korangi", expires_at=iso_utc(now_utc() + timedelta(hours=3)))
        don_later = self._sample_don(id=2, area="Korangi", expires_at=iso_utc(now_utc() + timedelta(hours=30)))
        don_far = self._sample_don(id=3, area="Surjani Town", expires_at=iso_utc(now_utc() + timedelta(hours=3)))
        recs = generate_recommendations([req], [don_far, don_later, don_soon])
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["donation"], 1)

    def test_partial_fulfillment_and_no_double_allocation(self):
        r1 = self._sample_req(id=1, urgency=3, quantity=12)
        r2 = self._sample_req(id=2, urgency=1, quantity=8)
        d1 = self._sample_don(id=1, quantity=10)
        recs = generate_recommendations([r1, r2], [d1], allow_partial=True)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["request"], 1)
        self.assertEqual(recs[0]["fulfillment_type"], "partial")
        self.assertEqual(recs[0]["recommended_quantity"], 10)

    def test_fairness_invariant_ignores_identity_markers(self):
        don = self._sample_don()
        r_a = self._sample_req(id=1, description="Need meals for family A", owner=1)
        r_b = self._sample_req(id=2, description="Need meals for family B Christian Hindu Muslim male female", owner=2)
        sa = score_match_pair(r_a, don, 15)
        sb = score_match_pair(r_b, don, 15)
        self.assertEqual(sa["score"], sb["score"])
        self.assertEqual(sa["factors"], sb["factors"])

    def test_fuzzy_duplicate_detection(self):
        existing = [self._sample_req(id=1, owner=5, area="Lyari", category="dry_ration", description="Monthly dry ration needed for family in Lyari")]
        dupes = detect_potential_duplicates(
            "monthly dry ration needed for family in Lyari please",
            "Lyari", "dry_ration", existing, owner_id=5,
        )
        self.assertTrue(len(dupes) >= 1)
        self.assertGreaterEqual(dupes[0]["similarity"], 0.7)

    def test_delivery_state_machine_enforces_pickup_confirmed(self):
        self.assertIn("Pickup Confirmed", DELIVERY_TRANSITIONS["Assigned"])
        self.assertNotIn("Delivered", DELIVERY_TRANSITIONS["Assigned"])
        self.assertNotIn("In Transit", DELIVERY_TRANSITIONS["Assigned"])
        self.assertNotIn("Delivered", DELIVERY_TRANSITIONS["Pickup Confirmed"])
        self.assertIn("Delivered", DELIVERY_TRANSITIONS["In Transit"])


if __name__ == "__main__":
    unittest.main()
