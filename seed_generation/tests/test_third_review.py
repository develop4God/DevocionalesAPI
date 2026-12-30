"""Findings from the third review of PR #58."""

import json
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

# The batch scripts import their siblings by bare name.
sys.path.insert(0, str(Path(__file__).parent.parent / "BATCH"))

import batch_repair
import batch_submit
from provider_adapter import RawResult

from seed_generation.generate_from_seed import generate_from_seed
from seed_generation.shared.prayer_ending import count_endings
from seed_generation.shared.providers import AnthropicGenerator, build_generator
from seed_generation.tools.validation_helper import run_checks

FIL = ["Amen", "Siya nawa"]
SEED = {
    day: {"versiculo": {"cita": "约翰福音 3:16", "texto": "神爱世人"}, "tags": []}
    for day in ("2027-08-01", "2027-08-02")
}


def write_json(path: Path, data) -> str:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(path)


class TempDirTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.seed = write_json(self.dir / "seed.json", SEED)


class SyncIdCheckTests(TempDirTest):
    def test_no_model_call_when_an_id_cannot_be_built(self):
        generator = mock.Mock()
        with (
            mock.patch(
                "seed_generation.generate_from_seed.build_generator",
                return_value=generator,
            ),
            redirect_stdout(StringIO()),
            self.assertRaisesRegex(Exception, "id code"),
        ):
            generate_from_seed(
                self.seed, "zh", "CNVS", "anthropic", str(self.dir), resume=False
            )
        generator.generate.assert_not_called()

    def test_checkpoint_survives_the_abort(self):
        checkpoint = self.dir / "checkpoint.json"
        checkpoint.write_text("{}", encoding="utf-8")
        with (
            mock.patch(
                "seed_generation.generate_from_seed.build_generator",
                return_value=mock.Mock(),
            ),
            mock.patch(
                "seed_generation.generate_from_seed.checkpoint_path_for",
                return_value=str(checkpoint),
            ),
            redirect_stdout(StringIO()),
            self.assertRaisesRegex(Exception, "id code"),
        ):
            generate_from_seed(
                self.seed, "zh", "CNVS", "anthropic", str(self.dir), resume=False
            )
        self.assertTrue(checkpoint.exists())


class SiyaNawaTests(unittest.TestCase):
    def test_ordinary_wording_is_not_a_second_closing(self):
        self.assertEqual(count_endings("Siya nawa ay pagpalain Mo kami. Amen.", FIL), 1)
        self.assertEqual(count_endings("Ito ang dalangin, siya nawa.", FIL), 1)

    def test_adjacent_closings_are_still_doubled(self):
        for prayer in ("siya nawa. Amen.", "Amen, siya nawa.", "Amen. Amen."):
            self.assertEqual(count_endings(prayer, FIL), 2, prayer)
        self.assertEqual(count_endings("Siya nawa. Siya nawa.", FIL), 2)


class LengthBoundsTests(unittest.TestCase):
    def test_chinese_uses_its_own_bounds(self):
        issues = run_checks("祷" * 180 + "阿们。", "思" * 345, "zh")
        self.assertEqual(issues, [])

    def test_short_chinese_is_still_reported(self):
        issues = " ".join(run_checks("阿们。", "思" * 100, "zh"))
        self.assertIn("reflexion too short", issues)
        self.assertIn("oracion too short", issues)


class RepairScopeTests(TempDirTest):
    def test_refetch_only_replaces_the_dates_being_repaired(self):
        state = write_json(
            self.dir / "state.json",
            {
                "provider": "anthropic",
                "master_lang": "es",
                "master_version": "RVR1960",
                "seed_path": self.seed,
                "job_id": "job",
            },
        )
        errors = write_json(self.dir / "errors.json", [{"date": "2027-08-02"}])
        existing = write_json(
            self.dir / "raw.json",
            {"data": {"es": {"2027-08-01": [{"reflexion": "edited by hand"}]}}},
        )
        reply = json.dumps({"reflexion": "new", "oracion": "new"})
        adapter = mock.Mock(model_id="m", model_cfg={}, max_tokens=10)
        adapter.collect.return_value = [
            RawResult(date_key=day, raw_text=reply) for day in SEED
        ]
        output = self.dir / "out.json"
        with (
            mock.patch.object(batch_repair, "load_adapter", return_value=adapter),
            mock.patch.object(
                batch_repair,
                "build_devotional",
                side_effect=lambda *a: {"reflexion": a[4]},
            ),
            redirect_stdout(StringIO()),
        ):
            batch_repair.repair(state, errors, existing, str(output))
        days = json.loads(output.read_text(encoding="utf-8"))["data"]["es"]
        self.assertEqual(days["2027-08-01"][0]["reflexion"], "edited by hand")
        self.assertEqual(days["2027-08-02"][0]["reflexion"], "new")


def message(text: str, stop: str = "end_turn"):
    return types.SimpleNamespace(
        usage=types.SimpleNamespace(input_tokens=1000, output_tokens=2000),
        stop_reason=stop,
        content=[types.SimpleNamespace(type="text", text=text)],
    )


class SyncUsageTests(TempDirTest):
    def test_sync_run_writes_usage_and_cost_including_failed_replies(self):
        client = mock.Mock()
        client.messages.create.side_effect = [
            message(json.dumps({"reflexion": "思" * 345, "oracion": "阿们"})),
            message("", stop="max_tokens"),
        ]
        with mock.patch("anthropic.Anthropic", return_value=client):
            generator = AnthropicGenerator("claude-sonnet-5-6", api_key="k")
        with (
            mock.patch(
                "seed_generation.generate_from_seed.build_generator",
                return_value=generator,
            ),
            redirect_stdout(StringIO()),
        ):
            generate_from_seed(
                self.seed,
                "zh",
                "和合本1919",
                "anthropic",
                str(self.dir),
                model="claude-sonnet-5-6",
                resume=False,
            )
        (path,) = self.dir.glob("*usage_zh_*.json")
        report = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(report["output_tokens"], 4000)
        self.assertEqual(
            [r["stop_reason"] for r in report["requests"]], ["end_turn", "max_tokens"]
        )
        # 2000 input at $2 and 4000 output at $10 per million tokens.
        self.assertAlmostEqual(report["cost_usd"], 0.044)


class SyncMaxTokensTests(unittest.TestCase):
    def test_request_carries_the_configured_cap(self):
        for alias, cap in (("claude-sonnet-5-6", 16000), ("some-raw-model", 4096)):
            client = mock.Mock()
            client.messages.create.return_value = message("ok")
            with (
                mock.patch("anthropic.Anthropic", return_value=client),
                mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "k"}),
            ):
                build_generator("anthropic", alias).generate("p")
            self.assertEqual(client.messages.create.call_args.kwargs["max_tokens"], cap)


class DryRunPreviewTests(TempDirTest):
    def preview(self, provider: str) -> tuple[dict, str]:
        out = StringIO()
        with redirect_stdout(out):
            path = batch_submit.dry_run(
                self.seed, "zh", "和合本1919", str(self.dir), provider=provider
            )
        first = Path(path).read_text(encoding="utf-8").splitlines()[0]
        return json.loads(first), out.getvalue()

    def test_anthropic_preview_is_the_split_that_is_submitted(self):
        record, printed = self.preview("anthropic")
        system, prompt = batch_submit.build_request_parts(
            "anthropic", "约翰福音 3:16", "zh", None, "神爱世人"
        )
        self.assertEqual((record["system_prompt"], record["prompt"]), (system, prompt))
        self.assertIn("anthropic", printed)
        self.assertNotIn("no provider", printed)

    def test_gemini_preview_has_no_system_prompt(self):
        record, _ = self.preview("gemini")
        self.assertNotIn("system_prompt", record)


if __name__ == "__main__":
    unittest.main()
