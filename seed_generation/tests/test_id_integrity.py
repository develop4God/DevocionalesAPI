import glob
import json
import os
import unittest
from datetime import date

from seed_generation.shared.id_integrity import (
    LANGUAGE_ID_FROM_DATE,
    check_id_integrity,
    id_has_language,
)


def _entry(eid="Juan316NVI20270801es", date="2027-08-01", lang="es"):
    return {"id": eid, "date": date, "language": lang}


class TestCheckIdIntegrity(unittest.TestCase):
    def test_valid_id_passes_and_is_recorded(self):
        seen = {}
        self.assertEqual(check_id_integrity(_entry(), seen), [])
        self.assertIn("Juan316NVI20270801es", seen)

    def test_duplicate_id_in_same_file_is_reported(self):
        seen = {}
        check_id_integrity(_entry(), seen)
        issues = check_id_integrity(_entry(), seen)
        self.assertEqual(len(issues), 1)
        self.assertIn("duplicate id", issues[0])

    def test_id_without_language_suffix_is_reported(self):
        issues = check_id_integrity(_entry(eid="Juan316NVI20270801"), {})
        self.assertEqual(len(issues), 1)
        self.assertIn("date+language", issues[0])

    def test_wrong_language_suffix_is_reported(self):
        self.assertEqual(len(check_id_integrity(_entry(lang="pt"), {})), 1)

    def test_missing_id_is_left_to_required_field_check(self):
        self.assertEqual(check_id_integrity({"date": "2027-08-01"}, {}), [])


class TestLegacyIds(unittest.TestCase):
    def test_pre_2027_id_without_language_passes(self):
        entry = _entry(eid="Juan316NVI20260101", date="2026-01-01")
        self.assertEqual(check_id_integrity(entry, {}), [])

    def test_pre_2027_duplicate_still_reported(self):
        entry = _entry(eid="Juan316NVI20260101", date="2026-01-01")
        seen = {}
        check_id_integrity(entry, seen)
        self.assertEqual(len(check_id_integrity(entry, seen)), 1)

    def test_year_boundary(self):
        self.assertFalse(id_has_language("2027-07-31"))
        self.assertTrue(id_has_language("2027-08-01"))
        self.assertEqual(LANGUAGE_ID_FROM_DATE, date(2027, 8, 1))

    def test_shipped_2027_dates_in_the_2026_series_keep_legacy_ids(self):
        entry = _entry(eid="Juan316NVI20270301", date="2027-03-01")
        self.assertEqual(check_id_integrity(entry, {}), [])

    def test_unparseable_date_is_held_to_the_strict_rule(self):
        self.assertTrue(id_has_language(""))
        self.assertTrue(id_has_language("not-a-date"))

    def test_2027_id_without_language_is_still_reported(self):
        issues = check_id_integrity(_entry(eid="Juan316NVI20270801"), {})
        self.assertEqual(len(issues), 1)


# Shipped file whose ids lack the date altogether ("इब्रानियों31HERV"); a data
# defect that predates this rule and cannot be changed without orphaning users.
KNOWN_LEGACY_ANOMALIES = {"Devocional_year_2026_hi_HERV.json"}


class TestCommittedYearFiles(unittest.TestCase):
    """Shipped 2025/2026 ids are user-state keys in the app: they must pass as-is."""

    def test_every_committed_year_file_passes(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        paths = glob.glob(
            os.path.join(root, "**", "Devocional_year_*.json"), recursive=True
        )
        self.assertTrue(paths, "no Devocional_year_*.json files found")
        failures = []
        for path in paths:
            if os.path.basename(path) in KNOWN_LEGACY_ANOMALIES:
                continue
            with open(path, encoding="utf-8") as f:
                data = json.load(f).get("data", {})
            seen = {}
            for days in data.values():
                for entries in days.values():
                    for entry in entries:
                        failures += check_id_integrity(entry, seen)
        self.assertEqual(failures[:3], [])
