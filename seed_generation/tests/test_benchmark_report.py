import contextlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import seed_generation.test_generate_ollama as harness
from seed_generation.tools.benchmark_report import (
    entry_metrics,
    failed_entry_metrics,
    render_table,
    summarize,
)
from seed_generation.tools.benchmark_report import (
    main as report_main,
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
        self.assertEqual(s["year_hours"], round(14.0 * 365 / 3600, 1))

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


class YearProjectionTest(unittest.TestCase):
    def test_failures_cost_time_but_deliver_nothing(self):
        ok = entry_metrics(RESULT, 10.0, "a", "b", "es")
        bad = failed_entry_metrics(20.0, "timeout")
        # 30 s of wall time bought 1 delivered entry
        self.assertEqual(summarize([ok, bad])["year_hours"], round(30 * 365 / 3600, 1))

    def test_no_successes_gives_zero_projection(self):
        self.assertEqual(summarize([failed_entry_metrics(5.0, "x")])["year_hours"], 0)


class TableAlignmentTest(unittest.TestCase):
    def test_rows_align_with_header_for_any_digit_count(self):
        small = summarize([entry_metrics(RESULT, 10.0, "a", "b", "es")])
        big = dict(small, entries=10, parsed=10)
        lines = render_table({"a": small, "b": big}).splitlines()
        self.assertEqual({len(line) for line in lines[2:]}, {len(lines[0])})


class MainTest(unittest.TestCase):
    def _write(self, directory, name, label):
        path = os.path.join(directory, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"label": label, "rows": []}, f)
        return path

    def test_duplicate_labels_fail_loudly(self):
        with tempfile.TemporaryDirectory() as d:
            paths = [self._write(d, "a.json", "run"), self._write(d, "b.json", "run")]
            with self.assertRaises(ValueError):
                report_main(paths)


class HarnessReportTest(unittest.TestCase):
    GOOD = {
        "response": json.dumps({"reflexion": "r" * 50, "oracion": "o" * 50}),
        "eval_count": 10,
        "eval_duration": 1_000_000_000,
    }

    def _run(self, call_side_effect, builder=None):
        with tempfile.TemporaryDirectory() as d:
            seed = os.path.join(d, "seed.json")
            shutil.copy(harness.DEFAULT_SEED, seed)
            report = os.path.join(d, "r.json")
            argv = ["x", "--seed", seed, "--limit", "2", "--report", report]
            with (
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(harness, "call_ollama", side_effect=call_side_effect),
            ):
                with contextlib.ExitStack() as stack:
                    if builder is not None:
                        stack.enter_context(
                            mock.patch.object(harness, "ContentBuilder", builder)
                        )
                    with contextlib.suppress(KeyboardInterrupt):
                        harness.main()
            if not os.path.exists(report):
                return None
            with open(report, encoding="utf-8") as f:
                return json.load(f)["rows"]

    def test_report_survives_interrupt(self):
        rows = self._run([self.GOOD, KeyboardInterrupt()])
        self.assertIsNotNone(rows)
        self.assertEqual(len(rows), 1)

    def test_validation_failure_is_a_failed_row(self):
        failing = mock.Mock()
        failing.return_value.merge.return_value.build.side_effect = (
            harness.DevotionalValidationError("bad")
        )
        rows = self._run([self.GOOD, self.GOOD], builder=failing)
        self.assertEqual([r["parsed"] for r in rows], [False, False])


if __name__ == "__main__":
    unittest.main()
