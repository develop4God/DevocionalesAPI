import unittest

from seed_generation.shared.id_integrity import check_id_integrity


def _entry(eid="Juan316NVI20270101es", date="2027-01-01", lang="es"):
    return {"id": eid, "date": date, "language": lang}


class TestCheckIdIntegrity(unittest.TestCase):
    def test_valid_id_passes_and_is_recorded(self):
        seen = {}
        self.assertEqual(check_id_integrity(_entry(), seen), [])
        self.assertIn("Juan316NVI20270101es", seen)

    def test_duplicate_id_in_same_file_is_reported(self):
        seen = {}
        check_id_integrity(_entry(), seen)
        issues = check_id_integrity(_entry(), seen)
        self.assertEqual(len(issues), 1)
        self.assertIn("duplicate id", issues[0])

    def test_id_without_language_suffix_is_reported(self):
        issues = check_id_integrity(_entry(eid="Juan316NVI20270101"), {})
        self.assertEqual(len(issues), 1)
        self.assertIn("date+language", issues[0])

    def test_wrong_language_suffix_is_reported(self):
        self.assertEqual(len(check_id_integrity(_entry(lang="pt"), {})), 1)

    def test_missing_id_is_left_to_required_field_check(self):
        self.assertEqual(check_id_integrity({"date": "2027-01-01"}, {}), [])
