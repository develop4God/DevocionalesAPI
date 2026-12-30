"""
test_ollama_options.py — Temperature is explicit for every generator; there is no implicit default.

gemma4:26b ships with temperature 1 in its Modelfile; the Hindi 2027 run showed that is
too loose. Every model alias in providers.yml must define `temperature`, build_generator
refuses a model without one, and Ollama always sends it in `options`.
"""

import json
import unittest
from unittest import mock

from seed_generation.shared.providers import (
    OllamaGenerator,
    _load_config,
    build_generator,
)


def _sent_body(gen: OllamaGenerator) -> dict:
    fake_resp = mock.MagicMock()
    fake_resp.__enter__.return_value.read.return_value = b'{"response": "ok"}'
    with mock.patch("urllib.request.urlopen", return_value=fake_resp) as urlopen:
        assert gen.generate("hi") == "ok"
    return json.loads(urlopen.call_args.args[0].data.decode("utf-8"))


class ExplicitTemperatureTests(unittest.TestCase):
    def test_ollama_always_sends_temperature_and_keeps_thinking_off(self):
        body = _sent_body(OllamaGenerator("m", temperature=0.4))
        self.assertEqual(body["options"], {"temperature": 0.4})
        self.assertFalse(body["think"])

    def test_ollama_requires_temperature(self):
        with self.assertRaises(TypeError):
            OllamaGenerator("m")

    def test_every_alias_in_providers_yml_defines_temperature(self):
        for provider, cfg in _load_config().items():
            if provider == "anthropic":  # the Claude API no longer accepts it
                continue
            for alias, model_cfg in cfg["models"].items():
                with self.subTest(provider=provider, alias=alias):
                    self.assertIsInstance(model_cfg.get("temperature"), (int, float))

    def test_gemma4_26b_alias_resolves_to_configured_temperature(self):
        self.assertEqual(build_generator("ollama", "gemma4-26b")._temperature, 0.3)

    def test_build_generator_rejects_model_without_temperature(self):
        with self.assertRaisesRegex(ValueError, "No temperature configured"):
            build_generator("ollama", "some-unlisted:tag")


if __name__ == "__main__":
    unittest.main()
