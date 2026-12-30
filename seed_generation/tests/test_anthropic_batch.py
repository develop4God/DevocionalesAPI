"""Claude provider: shared prompt, request shape, reply parsing and cost."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from seed_generation.BATCH.pipeline_shared import (
    _load_prayer_endings,
    build_request_prompt,
)
from seed_generation.BATCH.pipeline_shared import build_prompt as batch_prompt
from seed_generation.BATCH.provider_adapter import BatchRequest, load_adapter
from seed_generation.shared.anthropic_messages import cost_usd
from seed_generation.shared.generation_core import build_prompt
from seed_generation.shared.providers import AnthropicGenerator

# The batch scripts import their siblings by bare module name.
sys.path.insert(0, str(Path(__file__).parents[1] / "BATCH"))
from batch_collect import _save_usage_report  # noqa: E402
from batch_repair import _repair_model_alias  # noqa: E402
from provider_adapter import RawResult  # noqa: E402


def message(*blocks, stop_reason="end_turn"):
    return NS(
        content=list(blocks),
        stop_reason=stop_reason,
        usage=NS(input_tokens=100, output_tokens=40),
    )


THINKING = NS(type="thinking", thinking="")
TEXT = NS(type="text", text=' {"reflexion": "a"} ')


class PromptTests(unittest.TestCase):
    def test_without_verse_text_prompt_is_unchanged(self):
        self.assertEqual(
            build_prompt("John 3:16", "es"), build_prompt("John 3:16", "es", None)
        )
        self.assertNotIn("Verse text:", build_prompt("John 3:16", "es"))

    def test_claude_gets_shared_prompt_with_verse_text(self):
        got = build_request_prompt("anthropic", "约翰福音 3:16", "zh", None, "神爱世人")
        self.assertEqual(got, build_prompt("约翰福音 3:16", "zh", "神爱世人"))
        self.assertIn("Verse text: 神爱世人", got)

    def test_other_providers_keep_their_prompt(self):
        self.assertEqual(
            build_request_prompt("gemini", "John 3:16", "es", "hope", "x"),
            batch_prompt("John 3:16", "es", "hope", "x"),
        )


class PromptDetailTests(unittest.TestCase):
    def test_claude_keeps_the_language_variant_label(self):
        for lang, label in (("pt", "Brazilian Portuguese"), ("fil", "Filipino")):
            got = build_request_prompt("anthropic", "c", lang)
            self.assertIn(f"devotional in {label}", got)

    def test_claude_keeps_the_suggested_theme(self):
        got = build_request_prompt("anthropic", "c", "es", "hope")
        self.assertIn("Suggested theme: hope.", got)

    def test_chinese_canonical_ending_matches_published_files(self):
        self.assertEqual(_load_prayer_endings()["zh"][0], "阿们")


class RepairModelTests(unittest.TestCase):
    STATE = {"provider": "anthropic", "model_alias": "claude-opus-5-6"}

    def test_repair_reuses_the_submitted_model(self):
        self.assertEqual(
            _repair_model_alias(self.STATE, "anthropic", None), "claude-opus-5-6"
        )

    def test_explicit_model_other_provider_or_default(self):
        self.assertEqual(_repair_model_alias(self.STATE, "anthropic", "x"), "x")
        self.assertIsNone(_repair_model_alias(self.STATE, "gemini", None))
        state = {"provider": "anthropic", "model_alias": "default"}
        self.assertIsNone(_repair_model_alias(state, "anthropic", None))


class AdapterTests(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"})
        env.start()
        self.addCleanup(env.stop)

    def adapter(self, alias="claude-sonnet-5-6"):
        adapter = load_adapter("anthropic", alias)
        adapter._client = mock.MagicMock()
        return adapter

    def request(self, adapter, date="2027-08-01"):
        return BatchRequest(date, date, "p", adapter.model_id, adapter.max_tokens)

    def test_batch_params_have_effort_and_no_sampling_or_thinking(self):
        adapter = self.adapter()
        adapter.submit([self.request(adapter)])
        sent = adapter._client.messages.batches.create.call_args.kwargs["requests"]
        params = sent[0]["params"]
        self.assertEqual(params["model"], "claude-sonnet-5-6")
        self.assertEqual(params["output_config"], {"effort": "low"})
        self.assertGreaterEqual(params["max_tokens"], 16000)
        self.assertNotIn("temperature", params)
        self.assertNotIn("thinking", params)

    def test_model_without_effort_omits_output_config(self):
        adapter = self.adapter("claude-haiku-4-5")
        adapter.submit([self.request(adapter)])
        sent = adapter._client.messages.batches.create.call_args.kwargs["requests"]
        self.assertNotIn("output_config", sent[0]["params"])

    def collect(self, result):
        adapter = self.adapter()
        batches = adapter._client.messages.batches
        batches.retrieve.return_value = NS(
            processing_status="ended",
            request_counts=NS(processing=0, succeeded=1, errored=0),
        )
        batches.results.return_value = [NS(custom_id="d", result=result)]
        return adapter.collect("job", [self.request(adapter, "d")])[0]

    def test_text_is_read_after_a_thinking_block(self):
        got = self.collect(NS(type="succeeded", message=message(THINKING, TEXT)))
        self.assertTrue(got.succeeded)
        self.assertEqual(got.raw_text, '{"reflexion": "a"}')
        self.assertEqual(got.usage, {"input_tokens": 100, "output_tokens": 40})
        self.assertEqual(got.stop_reason, "end_turn")

    def test_truncated_refused_and_textless_replies_are_errors(self):
        for msg in (
            message(TEXT, stop_reason="max_tokens"),
            message(TEXT, stop_reason="refusal"),
            message(THINKING),
            message(),
        ):
            got = self.collect(NS(type="succeeded", message=msg))
            self.assertFalse(got.succeeded, msg)
            self.assertEqual(got.usage["output_tokens"], 40)

    def test_errored_batch_item(self):
        got = self.collect(NS(type="errored"))
        self.assertIn("batch_result_errored", got.error)

    def test_generator_skips_thinking_and_sends_no_temperature(self):
        generator = AnthropicGenerator("claude-sonnet-4-6", temperature=0.3)
        generator._client = mock.MagicMock()
        generator._client.messages.create.return_value = message(THINKING, TEXT)
        self.assertEqual(generator.generate("p"), '{"reflexion": "a"}')
        self.assertNotIn(
            "temperature", generator._client.messages.create.call_args.kwargs
        )


class CostTests(unittest.TestCase):
    CFG = {"cost_input_per_mtok": 2.0, "cost_output_per_mtok": 10.0}

    def test_batch_is_half_price(self):
        usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000}
        self.assertEqual(cost_usd(usage, self.CFG, batch=True), 6.0)
        self.assertEqual(cost_usd(usage, self.CFG), 12.0)

    def test_no_usage_costs_nothing(self):
        self.assertEqual(cost_usd({}, self.CFG), 0.0)


class UsageReportTests(unittest.TestCase):
    def test_report_totals_tokens_and_batch_cost(self):
        adapter = NS(model_cfg=CostTests.CFG, batch_strategy="native")
        results = [
            RawResult("a", "x", usage={"input_tokens": 500_000, "output_tokens": 0}),
            RawResult(
                "b", error="e", usage={"input_tokens": 500_000, "output_tokens": 0}
            ),
            RawResult("c", error="no usage"),
        ]
        with tempfile.TemporaryDirectory() as out:
            state = {
                "output_dir": out,
                "master_lang": "zh",
                "master_version": "v",
                "provider": "anthropic",
                "model_id": "m",
            }
            _save_usage_report(results, adapter, state)
            (path,) = Path(out).glob("batch_usage_*.json")
            report = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(report["cost_usd"], 1.0)
        self.assertEqual([r["date"] for r in report["requests"]], ["a", "b"])

    def test_retries_of_one_date_are_all_counted(self):
        adapter = NS(model_cfg=CostTests.CFG, batch_strategy="native")
        usage = {"input_tokens": 500_000, "output_tokens": 0}
        with tempfile.TemporaryDirectory() as out:
            state = {
                "output_dir": out,
                "master_lang": "zh",
                "master_version": "v",
                "provider": "anthropic",
                "model_id": "m",
            }
            _save_usage_report(
                [RawResult("a", "x", usage=usage)] * 2, adapter, state, batch=False
            )
            (path,) = Path(out).glob("batch_usage_*.json")
            report = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(report["input_tokens"], 1_000_000)
        self.assertEqual(report["cost_usd"], 2.0)


if __name__ == "__main__":
    unittest.main()
