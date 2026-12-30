"""
test_generation_core.py — Unit tests for generation_core.py's checkpoint/resume logic.

Covers three defects found in a real multi-hour local run (2026-08-27):
1. Checkpoint filenames built from an unsanitized external value (--model tag)
   silently break resume when the tag contains filesystem-unsafe characters.
2. Resume trusted completed_count as a loop index instead of checking which
   specific dates were actually completed.
3. Checkpoint saves were not atomic — a crash mid-write could corrupt the
   entire checkpoint file, not just the latest entry.
"""

import json
import os
import tempfile
import unittest

from seed_generation.shared.generation_core import (
    CheckpointStore,
    ContentBuilder,
    DevotionalValidationError,
    _load_id_codes,
    build_devotional_id,
    build_devotional_seed_entry,
    check_seed_ids,
    checkpoint_path_for,
    checkpoint_status,
    pending_dates,
    slugify_identifier,
    translate_tags,
)


class TestTranslateTags(unittest.TestCase):
    def test_english_returns_tags_unchanged(self):
        self.assertEqual(translate_tags(["abide", "faith"], "en"), ["abide", "faith"])

    def test_translates_known_tag_to_target_language(self):
        self.assertEqual(translate_tags(["abide"], "es"), ["Permanecer"])

    def test_unknown_tag_falls_back_to_original(self):
        self.assertEqual(translate_tags(["not-a-real-tag"], "es"), ["not-a-real-tag"])

    def test_normalizes_case_and_punctuation_before_lookup(self):
        self.assertEqual(translate_tags(["Abide"], "es"), ["Permanecer"])


class TestBuildDevotionalSeedEntry(unittest.TestCase):
    def test_builds_expected_shape(self):
        para_meditar = [{"cita": "Romanos 5:8", "texto": "texto"}]
        entry = build_devotional_seed_entry(
            "Juan 3:16", "texto del versiculo", para_meditar, ["fe"]
        )
        self.assertEqual(
            entry,
            {
                "versiculo": {"cita": "Juan 3:16", "texto": "texto del versiculo"},
                "para_meditar": para_meditar,
                "tags": ["fe"],
            },
        )

    def test_empty_para_meditar_and_tags_are_preserved_not_defaulted(self):
        entry = build_devotional_seed_entry("Juan 3:16", "texto", [], [])
        self.assertEqual(entry["para_meditar"], [])
        self.assertEqual(entry["tags"], [])


class TestContentBuilder(unittest.TestCase):
    def _seed_entry(self, **overrides):
        base = {
            "versiculo": {"cita": "Juan 3:16", "texto": "texto del versiculo"},
            "para_meditar": [{"cita": "Romanos 5:8", "texto": "texto"}],
            "tags": ["fe"],
        }
        base.update(overrides)
        return base

    def test_build_merges_arbitrary_fields_into_the_common_shape(self):
        builder = ContentBuilder("2027-08-01", self._seed_entry(), "es", "RVR1960")
        devo = builder.merge({"reflexion": "r", "oracion": "o"}).build()
        self.assertEqual(devo["id"], "Juan316RVR196020270801es")
        self.assertEqual(devo["date"], "2027-08-01")
        self.assertEqual(devo["language"], "es")
        self.assertEqual(devo["version"], "RVR1960")
        self.assertEqual(devo["versiculo"], 'Juan 3:16 RVR1960: "texto del versiculo"')
        self.assertEqual(devo["reflexion"], "r")
        self.assertEqual(devo["oracion"], "o")

    def test_build_works_with_a_different_field_set_for_another_format(self):
        # The generalization this class exists for: any fields dict merges in,
        # not just devotional's reflexion/oracion.
        builder = ContentBuilder("2027-01-01", self._seed_entry(), "es", "RVR1960")
        devo = builder.merge({"discussion_questions": ["q1", "q2"]}).build()
        self.assertEqual(devo["discussion_questions"], ["q1", "q2"])
        self.assertNotIn("reflexion", devo)

    def test_missing_cita_raises_validation_error(self):
        seed_entry = self._seed_entry(versiculo={"cita": "", "texto": "x"})
        builder = ContentBuilder("2027-01-01", seed_entry, "es", "RVR1960")
        with self.assertRaises(DevotionalValidationError):
            builder.merge({"reflexion": "r"}).build()

    def test_empty_para_meditar_raises_validation_error(self):
        seed_entry = self._seed_entry(para_meditar=[])
        builder = ContentBuilder("2027-01-01", seed_entry, "es", "RVR1960")
        with self.assertRaises(DevotionalValidationError):
            builder.merge({"reflexion": "r"}).build()

    def test_missing_tags_default_to_devotional_fe(self):
        seed_entry = self._seed_entry(tags=[])
        builder = ContentBuilder("2027-01-01", seed_entry, "es", "RVR1960")
        devo = builder.merge({"reflexion": "r"}).build()
        self.assertEqual(devo["tags"], ["devotional", "fe"])


class TestCheckpointPathFor(unittest.TestCase):
    def test_uses_model_when_given(self):
        path = checkpoint_path_for("out", "ollama", "gemma4:26b")
        self.assertIn(slugify_identifier("gemma4:26b"), path)

    def test_falls_back_to_provider_when_no_model(self):
        path = checkpoint_path_for("out", "gemini", None)
        self.assertIn("gemini", path)

    def test_joined_under_output_dir(self):
        path = checkpoint_path_for("some/out/dir", "ollama", "gemma4:26b")
        self.assertTrue(path.startswith("some/out/dir"))


class TestSlugifyIdentifier(unittest.TestCase):
    def test_colon_is_sanitized(self):
        self.assertNotIn(":", slugify_identifier("gemma4:26b"))

    def test_slash_is_sanitized(self):
        self.assertNotIn("/", slugify_identifier("some/model"))

    def test_safe_value_is_unchanged_shape(self):
        # Already-safe values shouldn't be mangled beyond recognition.
        result = slugify_identifier("gemma4-26b")
        self.assertEqual(result, "gemma4-26b")

    def test_distinct_unsafe_values_do_not_collide(self):
        # Two different unsafe tags must not sanitize to the same identifier —
        # a collision here would silently merge two different runs' checkpoints.
        a = slugify_identifier("gemma4:26b")
        b = slugify_identifier("gemma4/26b")
        self.assertNotEqual(a, b)


class TestPendingDates(unittest.TestCase):
    def test_skips_only_dates_actually_completed(self):
        all_dates = ["2027-01-01", "2027-01-02", "2027-01-03"]
        completed = {"2027-01-01": {}}
        self.assertEqual(
            pending_dates(all_dates, completed), ["2027-01-02", "2027-01-03"]
        )

    def test_non_prefix_completion_set_is_still_handled_correctly(self):
        # The bug: real runs don't always complete an exact chronological prefix.
        # If completed dates are NOT the first N of all_dates, index-based resume
        # (start_index = len(completed)) would silently redo or skip real work.
        # Content-based resume must handle this correctly regardless of order.
        all_dates = ["2027-01-01", "2027-01-02", "2027-01-03", "2027-01-04"]
        completed = {"2027-01-01": {}, "2027-01-03": {}}
        self.assertEqual(
            pending_dates(all_dates, completed), ["2027-01-02", "2027-01-04"]
        )

    def test_empty_completed_returns_all_dates(self):
        all_dates = ["2027-01-01", "2027-01-02"]
        self.assertEqual(pending_dates(all_dates, {}), all_dates)

    def test_fully_completed_returns_empty(self):
        all_dates = ["2027-01-01", "2027-01-02"]
        completed = {"2027-01-01": {}, "2027-01-02": {}}
        self.assertEqual(pending_dates(all_dates, completed), [])


class TestCheckpointStatus(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.checkpoint_file = os.path.join(self.tmpdir.name, "checkpoint.json")

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_no_checkpoint_file_returns_none(self):
        self.assertIsNone(
            checkpoint_status(self.checkpoint_file, total=10, seed_path="seed.json")
        )

    def test_reports_done_and_pending_counts(self):
        CheckpointStore(self.checkpoint_file).save(
            {"2027-01-01": {}, "2027-01-02": {}},
            2,
            "seed.json",
            "es",
            "RVR1960",
            "out/",
        )
        status = checkpoint_status(self.checkpoint_file, total=5, seed_path="seed.json")
        self.assertEqual(status["done"], 2)
        self.assertEqual(status["pending"], 3)
        self.assertEqual(status["total"], 5)
        self.assertTrue(status["seed_matches"])

    def test_flags_seed_mismatch(self):
        CheckpointStore(self.checkpoint_file).save(
            {"2027-01-01": {}}, 1, "old_seed.json", "es", "RVR1960", "out/"
        )
        status = checkpoint_status(
            self.checkpoint_file, total=5, seed_path="new_seed.json"
        )
        self.assertFalse(status["seed_matches"])

    def test_readable_without_knowing_total_or_seed_path_in_advance(self):
        # A discovery tool (e.g. a dashboard scanning many checkpoints) needs
        # to read a checkpoint's own metadata (provider, model, seed_path,
        # done count) BEFORE it knows total/seed_path — those two args must
        # be optional, with seed_matches/pending simply omitted when unknown.
        CheckpointStore(self.checkpoint_file).save(
            {"2027-01-01": {}},
            1,
            "seed.json",
            "es",
            "RVR1960",
            "out/",
            provider="ollama",
            model="gemma4:26b",
        )
        status = checkpoint_status(self.checkpoint_file)
        self.assertEqual(status["done"], 1)
        self.assertEqual(status["provider"], "ollama")
        self.assertEqual(status["checkpoint_seed_path"], "seed.json")
        self.assertIsNone(status["pending"])
        self.assertIsNone(status["seed_matches"])


class TestCheckpointStoreAtomicSave(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.checkpoint_file = os.path.join(self.tmpdir.name, "checkpoint.json")

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_save_produces_valid_json(self):
        store = CheckpointStore(self.checkpoint_file)
        store.save({"2027-01-01": {"id": "x"}}, 1, "seed.json", "es", "RVR1960", "out/")
        with open(self.checkpoint_file, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["completed_count"], 1)

    def test_save_stores_provider_and_model_for_discovery(self):
        # A dashboard/status tool must be able to resume a checkpoint without
        # the user re-typing --provider/--model — the checkpoint needs to
        # remember them itself, not rely solely on its (lossy, slugified)
        # filename as the only source of truth.
        store = CheckpointStore(self.checkpoint_file)
        store.save(
            {"2027-01-01": {"id": "x"}},
            1,
            "seed.json",
            "es",
            "RVR1960",
            "out/",
            provider="ollama",
            model="gemma4:26b",
        )
        with open(self.checkpoint_file, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["provider"], "ollama")
        self.assertEqual(data["model"], "gemma4:26b")

    def test_save_without_provider_model_still_works(self):
        # Backward compatibility: existing call sites that don't pass these
        # new optional kwargs must keep working unchanged.
        store = CheckpointStore(self.checkpoint_file)
        store.save({"2027-01-01": {"id": "x"}}, 1, "seed.json", "es", "RVR1960", "out/")
        with open(self.checkpoint_file, encoding="utf-8") as f:
            data = json.load(f)
        self.assertIsNone(data.get("provider"))
        self.assertIsNone(data.get("model"))

    def test_no_leftover_temp_file_after_save(self):
        store = CheckpointStore(self.checkpoint_file)
        store.save({"2027-01-01": {"id": "x"}}, 1, "seed.json", "es", "RVR1960", "out/")
        leftovers = [f for f in os.listdir(self.tmpdir.name) if f != "checkpoint.json"]
        self.assertEqual(leftovers, [])


class BuildPromptStyleHintTests(unittest.TestCase):
    def test_arabic_prompt_includes_style_hint(self):
        from seed_generation.shared.generation_core import build_prompt

        self.assertIn("about 380 words", build_prompt("يوحنا 3:16", "ar"))

    def test_other_languages_prompt_has_no_style_hint(self):
        from seed_generation.shared.generation_core import build_prompt

        for lang in ("es", "en", "pt", "fr"):
            self.assertNotIn("380 words", build_prompt("John 3:16", lang))


class BuildPromptClosingPhraseTests(unittest.TestCase):
    def test_non_english_forbids_english_closing_phrase(self):
        from seed_generation.shared.generation_core import build_prompt

        for lang in ("es", "pt", "de", "ar"):
            prompt = build_prompt("Juan 3:16", lang)
            self.assertIn(f"translated into {lang}", prompt)
            self.assertIn("do not output those words in English", prompt)
            self.assertIn("exactly ONCE", prompt)

    def test_english_prompt_asks_for_english_closing_phrase(self):
        from seed_generation.shared.generation_core import build_prompt

        prompt = build_prompt("John 3:16", "en")
        self.assertIn("'in the name of Jesus, amen', written in English.", prompt)
        self.assertNotIn("do not output those words in English", prompt)
        self.assertNotIn("do not mix in any English words", prompt)
        self.assertIn("exactly ONCE", prompt)


if __name__ == "__main__":
    unittest.main()


class TestBuildDevotionalId(unittest.TestCase):
    def test_same_passage_date_version_differs_by_language(self):
        # Regression: es/NVI and pt/NVI both spell "1 Pedro" alike and collided.
        es = build_devotional_id("1 Pedro 1:6-7", "NVI", "2027-08-03", "es")
        pt = build_devotional_id("1 Pedro 1:6-7", "NVI", "2027-08-03", "pt")
        self.assertEqual(es, "1Pedro167NVI20270803es")
        self.assertEqual(pt, "1Pedro167NVI20270803pt")

    def test_language_is_required(self):
        with self.assertRaises(TypeError):
            build_devotional_id("Juan 3:16", "NVI", "2027-08-01")

    def test_empty_language_is_rejected(self):
        with self.assertRaises(ValueError):
            build_devotional_id("Juan 3:16", "NVI", "2027-08-01", "")

    def test_ids_before_the_language_cutover_keep_the_shipped_format(self):
        # The app keys read-state/notes on shipped ids: regenerating 2025/2026
        # content must not change them.
        self.assertEqual(
            build_devotional_id("1 Pedro 1:6-7", "NVI", "2026-08-03", "es"),
            "1Pedro167NVI20260803",
        )
        self.assertEqual(
            build_devotional_id("1 Pedro 1:6-7", "NVI", "2027-07-31", "pt"),
            "1Pedro167NVI20270731",
        )


class TestChineseIdUsesLatinLetters(unittest.TestCase):
    def test_book_and_version_are_latin(self):
        self.assertEqual(
            build_devotional_id("希伯来书 13:6", "和合本1919", "2027-08-01", "zh"),
            "Hebrews136CUV191920270801zh",
        )

    def test_second_version_and_numbered_book(self):
        self.assertEqual(
            build_devotional_id("约翰壹书 1:8-9", "新译本", "2027-08-01", "zh"),
            "1John189CNV20270801zh",
        )

    def test_every_book_name_is_mapped_to_latin(self):
        books = _load_id_codes()["zh"]["books"]
        self.assertEqual(len(set(books.values())), 66)
        for latin in books.values():
            self.assertTrue(latin.isascii(), latin)

    def test_unknown_book_or_version_is_rejected(self):
        with self.assertRaises(ValueError):
            build_devotional_id("未知书 1:1", "和合本1919", "2027-08-01", "zh")
        with self.assertRaises(ValueError):
            build_devotional_id("希伯来书 1:1", "未知版本", "2027-08-01", "zh")

    def test_extra_spaces_before_reference(self):
        self.assertEqual(
            build_devotional_id("腓立比书  2:5", "和合本1919", "2027-08-01", "zh"),
            "Philippians25CUV191920270801zh",
        )

    def test_unmapped_version_is_a_validation_error(self):
        with self.assertRaises(DevotionalValidationError):
            build_devotional_id("希伯来书 1:1", "CUV1919", "2027-08-01", "zh")

    def test_seed_check_rejects_before_any_paid_call(self):
        seed = {"2027-08-01": {"versiculo": {"cita": "希伯来书 13:6"}}}
        check_seed_ids(seed, ["2027-08-01"], "和合本1919", "zh")
        with self.assertRaises(DevotionalValidationError):
            check_seed_ids(seed, ["2027-08-01"], "CNVS", "zh")

    def test_shipped_dates_keep_their_format(self):
        self.assertEqual(
            build_devotional_id("希伯来书 3:1", "和合本1919", "2026-08-01", "zh"),
            "希伯来书31和合本191920260801",
        )


if __name__ == "__main__":
    unittest.main()
