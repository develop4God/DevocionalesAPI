"""Chinese textual notes split across verses must not leak into seed verses."""

import unittest

from seed_generation.tools.build_seed_for_language import drop_split_variant_notes


class SplitVariantNoteTests(unittest.TestCase):
    def test_trailing_start_of_a_note(self):
        self.assertEqual(
            drop_split_variant_notes("饶恕你们的过犯。”（有些抄本有第"),
            "饶恕你们的过犯。”",
        )

    def test_trailing_start_with_small_parenthesis(self):
        self.assertEqual(
            drop_split_variant_notes("天父的面。﹙有些抄本有第"), "天父的面。"
        )

    def test_leading_end_of_a_note(self):
        self.assertEqual(
            drop_split_variant_notes("节：“人子来。”﹚ 你们认为怎样？"),
            "你们认为怎样？",
        )

    def test_leading_note_of_an_omitted_verse(self):
        self.assertEqual(
            drop_split_variant_notes("〔有古卷在此有『人子来。』〕」 一个人"),
            "一个人",
        )

    def test_complete_notes_and_normal_text_are_kept(self):
        for text in (
            "说〔有古卷作『流泪』〕：「我信」",
            "（大卫的诗。）耶和华是我的亮光",
            "节期到了。",
            "In the beginning (of all).",
            "",
        ):
            self.assertEqual(drop_split_variant_notes(text), text)


if __name__ == "__main__":
    unittest.main()
