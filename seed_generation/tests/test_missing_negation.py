"""
test_missing_negation.py — Unit tests for the Hindi dropped-negation check.

Cases come from real gemma4:26b HIOV 2027 output: "...केवल एक विचार है, बल्कि..."
(negation dropped, meaning inverted) must be flagged; correct constructions with
"नहीं", "न केवल", "बिना" or "न बनें" before "बल्कि" must not be.
"""

import unittest

from seed_generation.shared.missing_negation import find_missing_negation


class HindiMissingNegationTests(unittest.TestCase):
    def test_dropped_negation_is_flagged(self):
        for text in (
            "यह केवल एक विचार है, बल्कि एक जीवंत वास्तविकता है।",
            "हमारी शक्ति हमारी अपनी क्षमता में है, बल्कि उस पवित्र आत्मा में है।",
        ):
            with self.subTest(text=text):
                self.assertIsNotNone(find_missing_negation(text, "hi"))

    def test_correct_negations_are_not_flagged(self):
        for text in (
            "यह सामर्थ्य केवल जीवित रहने के लिए नहीं, बल्कि गवाही देने के लिए है।",
            "हम केवल ज्ञान के संग्राहक न बनें, बल्कि सेवा के उदाहरण बनें।",
            "जब हम बिना किसी दबाव के, बल्कि प्रेम से साझा करते हैं।",
            "यह न केवल विचार है बल्कि वास्तविकता है।",
        ):
            with self.subTest(text=text):
                self.assertIsNone(find_missing_negation(text, "hi"))

    def test_text_without_contrast_word_and_other_languages_are_ignored(self):
        self.assertIsNone(find_missing_negation("परमेश्वर प्रेम है।", "hi"))
        self.assertIsNone(
            find_missing_negation("It is only an idea, but rather real.", "en")
        )

    def test_only_the_offending_sentence_is_returned(self):
        text = "यह ठीक है नहीं, बल्कि सही। यह केवल एक भावना है, बल्कि सत्य है।"
        self.assertEqual(
            find_missing_negation(text, "hi"), "यह केवल एक भावना है, बल्कि सत्य है"
        )


if __name__ == "__main__":
    unittest.main()
