"""Findings from the second review of PR #58."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from seed_generation.BATCH.pipeline_shared import _check_prayer_ending
from seed_generation.shared.prayer_ending import count_endings, ends_with_any
from seed_generation.tools import build_seed_for_language as builder
from seed_generation.tools.seed_content_validator import run_phase1_checks
from seed_generation.tools.validation_helper import run_checks

NOTE = "〔有古卷在此有『人子来。』〕」"
VERSES = {
    "Matthew 18:11": NOTE,
    "Matthew 18:11-13": f"{NOTE} 十二节。 十三节。",
    "Matthew 18:12": "十二节。",
    "Matthew 18:12-13": "十二节。 十三节。",
    "John 1:1": "太初有道。",
}


def fake_resolve(_resolver, ref):
    return ref, VERSES[ref], None


class EmptyPrayerTests(unittest.TestCase):
    def test_empty_or_punctuation_only_prayer_is_reported_not_raised(self):
        for lang in ("zh", "ru", "es"):
            for prayer in ("", "。.!"):
                passed, issues, flags = run_phase1_checks("x", prayer, lang)
                self.assertFalse(flags["prayer_ending"], (lang, prayer))


class SeedVerseTests(unittest.TestCase):
    def build(self, cita, para):
        source = {
            "2027-08-01": {
                "versiculo": {"cita": cita},
                "para_meditar": [{"cita": para}],
                "tags": [],
            }
        }
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "en.json", Path(tmp) / "zh.json"
            src.write_text(json.dumps(source), encoding="utf-8")
            with (
                mock.patch.object(builder, "VerseResolver") as resolver,
                mock.patch.object(builder, "resolve_whole_block", fake_resolve),
                mock.patch.object(builder, "_strip_s_prefix", lambda c: c),
            ):
                resolver.return_value.__enter__.return_value = SimpleNamespace()
                builder.build_seed(str(src), "db", "zh", str(out))
            return json.loads(out.read_text(encoding="utf-8"))

    def test_omitted_first_verse_leaves_the_citation_range(self):
        entry = self.build("Matthew 18:11-13", "Matthew 18:11-13")["2027-08-01"]
        for verse in (entry["versiculo"], entry["para_meditar"][0]):
            self.assertEqual(verse["cita"], "Matthew 18:12-13")
            self.assertEqual(verse["texto"], "十二节。 十三节。")

    def test_note_only_key_verse_is_an_error_not_an_empty_entry(self):
        self.assertEqual(self.build("Matthew 18:11", "John 1:1"), {})

    def test_note_only_reflection_verse_is_left_out(self):
        entry = self.build("John 1:1", "Matthew 18:11")["2027-08-01"]
        self.assertEqual(entry["para_meditar"], [])


class EndingTests(unittest.TestCase):
    def test_misspelled_hindi_amen_is_rejected(self):
        self.assertFalse(_check_prayer_ending("नाम में आमन", "hi"))

    def test_arabic_vowel_marks_are_ignored(self):
        self.assertTrue(ends_with_any("آمِين.", ["آمين"]))

    def test_multi_word_ending_with_extra_space(self):
        self.assertTrue(ends_with_any("siya  \nnawa.", ["Siya nawa"]))

    def test_doubled_endings_in_any_script(self):
        self.assertEqual(count_endings("奉主名求，阿们。阿们。", ["阿们"]), 2)
        self.assertEqual(count_endings("Amén, amen.", ["Amén"]), 2)
        self.assertEqual(count_endings("The lament. Amen.", ["Amen"]), 1)

    def test_arabic_faithful_is_not_a_second_amen(self):
        endings = ["آمين", "أمين"]
        self.assertEqual(count_endings("أنت إله أمين. باسم يسوع، آمين.", endings), 1)
        self.assertEqual(count_endings("آمين. آمين.", endings), 2)
        self.assertTrue(ends_with_any("باسم يسوع، أمين.", endings))

    def test_glued_korean_amens_are_counted(self):
        self.assertEqual(count_endings("아멘아멘", ["아멘"]), 2)

    def test_both_validators_flag_a_doubled_chinese_amen(self):
        _, issues, flags = run_phase1_checks("x", "阿们。阿们。", "zh")
        self.assertFalse(flags["double_amen"])
        self.assertIn(
            "double Amen artifact in closing", run_checks("阿们。阿们。", "x", "zh")
        )


if __name__ == "__main__":
    unittest.main()
