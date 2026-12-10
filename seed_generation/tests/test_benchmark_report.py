import unittest

from seed_generation.tools.benchmark_report import (
    entry_metrics,
    failed_entry_metrics,
    render_table,
    summarize,
)

RESULT = {
    "load_duration": 2_000_000_000,
    "prompt_eval_duration": 1_000_000_000,
    "eval_duration": 10_000_000_000,
    "eval_count": 50,
}


class EntryMetricsTest(unittest.TestCase):
    def test_converts_ollama_durations_and_tok_s(self):
        m = entry_metrics(RESULT, 15.0, "a" * 10, "b" * 10, "es")
        self.assertEqual(m["tok_s"], 5.0)
        self.assertEqual(m["load_s"], 2.0)
        self.assertEqual(m["prompt_eval_s"], 1.0)
        self.assertEqual(m["wall_s"], 15.0)
        self.assertEqual(m["tokens"], 50)
        self.assertTrue(m["parsed"])

    def test_zero_eval_duration_gives_zero_tok_s(self):
        m = entry_metrics({"eval_count": 5}, 1.0, "a", "b", "es")
        self.assertEqual(m["tok_s"], 0)

    def test_out_of_bounds_lengths_flagged(self):
        m = entry_metrics(RESULT, 1.0, "x", "y", "es")
        self.assertFalse(m["in_bounds"])

    def test_dropped_hindi_negation_flagged(self):
        text = "यह केवल एक विचार है, बल्कि सत्य है।"
        m = entry_metrics(RESULT, 1.0, text, "प्रार्थना", "hi")
        self.assertTrue(m["negation_issue"])

    def test_non_hindi_never_flags_negation(self):
        m = entry_metrics(RESULT, 1.0, "x", "y", "es")
        self.assertFalse(m["negation_issue"])


class SummaryTest(unittest.TestCase):
    def test_failed_entry_is_counted_not_averaged(self):
        ok = entry_metrics(RESULT, 10.0, "a", "b", "es")
        bad = failed_entry_metrics(4.0, "bad json")
        s = summarize([ok, bad])
        self.assertEqual(s["entries"], 2)
        self.assertEqual(s["parsed"], 1)
        self.assertEqual(s["mean_wall_s"], 10.0)
        self.assertEqual(s["year_hours"], round(10.0 * 365 / 3600, 1))

    def test_empty_rows_do_not_divide_by_zero(self):
        s = summarize([])
        self.assertEqual(s["entries"], 0)
        self.assertEqual(s["mean_tok_s"], 0)

    def test_only_failures(self):
        s = summarize([failed_entry_metrics(1.0, "x")])
        self.assertEqual(s["parsed"], 0)
        self.assertEqual(s["mean_wall_s"], 0)

    def test_table_has_one_line_per_label(self):
        s = summarize([entry_metrics(RESULT, 10.0, "a", "b", "es")])
        table = render_table({"oracle": s, "local": s})
        self.assertIn("oracle", table)
        self.assertIn("local", table)
        self.assertEqual(len(table.splitlines()), 4)


if __name__ == "__main__":
    unittest.main()
