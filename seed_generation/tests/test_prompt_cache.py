import types
import unittest

from seed_generation.shared.anthropic_messages import (
    build_params,
    cost_usd,
    parse_message,
)
from seed_generation.shared.generation_core import build_prompt, build_prompt_parts


class TestPromptParts(unittest.TestCase):
    def test_instructions_are_identical_for_every_verse(self):
        a = build_prompt_parts("希伯来书 13:6", "zh", "甲", "主题", "和合本1919")
        b = build_prompt_parts("约翰福音 3:16", "zh", "乙", None, "和合本1919")
        self.assertEqual(a[0], b[0])
        self.assertNotIn("希伯来书", a[0])
        for text in ("希伯来书 13:6", "甲", "主题"):
            self.assertIn(text, a[1])

    def test_keeps_the_rules_of_the_single_prompt(self):
        system, _ = build_prompt_parts("Juan 3:16", "es")
        whole = build_prompt("Juan 3:16", "es")
        self.assertTrue(whole.endswith(system.split("\n\n", 1)[1]))


class TestCachedRequest(unittest.TestCase):
    def test_system_block_is_marked_for_caching(self):
        params = build_params("m", 10, "verse", system="rules")
        self.assertEqual(params["system"][0]["text"], "rules")
        self.assertEqual(
            params["system"][0]["cache_control"], {"type": "ephemeral", "ttl": "1h"}
        )
        self.assertNotIn("system", build_params("m", 10, "verse"))

    def test_cache_tokens_are_recorded(self):
        usage = types.SimpleNamespace(
            input_tokens=1,
            output_tokens=2,
            cache_creation_input_tokens=3,
            cache_read_input_tokens=None,
        )
        message = types.SimpleNamespace(
            usage=usage,
            stop_reason="end_turn",
            content=[types.SimpleNamespace(type="text", text="x")],
        )
        self.assertEqual(
            parse_message(message).usage,
            {"input_tokens": 1, "output_tokens": 2, "cache_creation_input_tokens": 3},
        )

    def test_cache_tokens_are_priced(self):
        cfg = {
            "cost_input_per_mtok": 2.0,
            "cost_output_per_mtok": 10.0,
            "cost_cache_read_per_mtok": 0.1,
        }
        usage = {
            "cache_creation_input_tokens": 1_000_000,
            "cache_read_input_tokens": 1_000_000,
        }
        self.assertAlmostEqual(cost_usd(usage, cfg), 4.1)
        self.assertAlmostEqual(cost_usd(usage, cfg, batch=True), 2.05)
