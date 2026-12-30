"""
provider_adapter.py
───────────────────
Provider-agnostic adapter layer for devotional batch generation.

Each adapter exposes the same interface:
  submit(requests)  → job_id (str)
  collect(job_id)   → list[RawResult]

RawResult is a simple dataclass: date_key, raw_text, error

Usage:
  from provider_adapter import load_adapter
  adapter = load_adapter(provider="gemini", model_alias="gemini-2.0-flash")
  job_id  = adapter.submit(requests)          # returns immediately
  results = adapter.collect(job_id)           # blocks until done
"""

from __future__ import annotations

import datetime
import json
import os
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yaml

from seed_generation.shared.anthropic_messages import build_params, parse_message

# ─────────────────────────────────────────────────────────────────────────────
# Config loader
# ─────────────────────────────────────────────────────────────────────────────

_PROVIDERS_YML = Path(__file__).parent / "providers.yml"


def _load_providers_config() -> dict:
    with open(_PROVIDERS_YML, encoding="utf-8") as f:
        return yaml.safe_load(f)["providers"]


# ─────────────────────────────────────────────────────────────────────────────
# Data types
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class BatchRequest:
    """One generation request: a single seed entry."""

    date_key: str
    custom_id: str  # safe slug derived from date_key
    prompt: str
    model_id: str
    max_tokens: int = 4096
    # Shared, byte-identical across every request in a batch (persona +
    # instructions, no verse/topic) — only used by FireworksAdapter, which
    # passes it once as the batch job's own system_prompt (Fireworks'
    # documented "System Prompt Optimization", see FIREWORKS_BATCH_API.md)
    # instead of repeating it in every dataset line. None for providers that
    # don't support this (Anthropic, Gemini use `prompt` as a self-contained
    # single message instead).
    system_prompt: str | None = None


@dataclass
class RawResult:
    """Raw result from the provider — before JSON parsing."""

    date_key: str
    raw_text: Optional[str] = None  # None when error
    error: Optional[str] = None  # None when success
    stop_reason: Optional[str] = None
    usage: Optional[dict] = None  # token counts, when the provider reports them

    @property
    def succeeded(self) -> bool:
        return self.error is None and self.raw_text is not None


# ─────────────────────────────────────────────────────────────────────────────
# Abstract base
# ─────────────────────────────────────────────────────────────────────────────


class BaseAdapter(ABC):
    """All adapters must implement submit + collect."""

    def __init__(self, provider_cfg: dict, model_alias: str):
        self._cfg = provider_cfg
        self._model_cfg = provider_cfg["models"][model_alias]
        self._model_id = self._model_cfg["model_id"]
        self._max_tokens = self._model_cfg.get("max_tokens", 4096)
        api_key_env = provider_cfg["api_key_env"]
        self._api_key = os.environ.get(api_key_env, "")
        if not self._api_key:
            raise ValueError(f"API key not set. Add {api_key_env!r} to your .env file.")

    @abstractmethod
    def submit(self, requests: list[BatchRequest]) -> str:
        """Submit all requests. Returns a job_id string."""

    @abstractmethod
    def collect(self, job_id: str, requests: list[BatchRequest]) -> list[RawResult]:
        """Block until done. Returns one RawResult per request."""

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def quality(self) -> str:
        return self._model_cfg.get("quality", "unknown")

    @property
    def max_tokens(self) -> int:
        return self._max_tokens

    @property
    def model_cfg(self) -> dict:
        return self._model_cfg

    @property
    def batch_strategy(self) -> str:
        return self._cfg.get("batch_strategy", "unknown")


# ─────────────────────────────────────────────────────────────────────────────
# Anthropic adapter  (native batch API)
# ─────────────────────────────────────────────────────────────────────────────


class AnthropicAdapter(BaseAdapter):
    """
    Uses Anthropic Message Batches API.
    submit() → batch_id
    collect() → polls until ended, streams JSONL results
    """

    def __init__(self, provider_cfg: dict, model_alias: str):
        super().__init__(provider_cfg, model_alias)
        try:
            import anthropic as _anthropic
        except ImportError:
            raise ImportError("Run: uv sync")
        self._client = _anthropic.Anthropic(api_key=self._api_key)
        self._poll_interval = provider_cfg["defaults"].get("poll_interval_seconds", 60)

    def _params(self, request: BatchRequest) -> dict:
        return build_params(
            request.model_id,
            request.max_tokens,
            request.prompt,
            self._model_cfg.get("effort"),
            system=request.system_prompt,
        )

    def _to_jsonl_line(self, request: BatchRequest) -> str:
        """One batch item as sent; also what --dry-run-full shows."""
        return json.dumps(
            {"custom_id": request.custom_id, "params": self._params(request)},
            ensure_ascii=False,
        )

    def _result(self, date_key: str, message) -> RawResult:
        reply = parse_message(message)
        return RawResult(
            date_key=date_key,
            raw_text=reply.text,
            error=reply.error,
            stop_reason=reply.stop_reason,
            usage=reply.usage,
        )

    def submit(self, requests: list[BatchRequest]) -> str:
        batch_requests = [
            {"custom_id": r.custom_id, "params": self._params(r)} for r in requests
        ]
        batch = self._client.messages.batches.create(requests=batch_requests)
        print(f"INFO: Anthropic batch submitted — ID: {batch.id}")
        print(f"INFO: Status: {batch.processing_status}")
        print(f"INFO: Expires: {batch.expires_at}")
        return batch.id

    def collect(self, job_id: str, requests: list[BatchRequest]) -> list[RawResult]:
        # Build lookup: custom_id → date_key
        cid_map = {r.custom_id: r.date_key for r in requests}

        # Poll until ended
        print(f"INFO: Polling Anthropic batch {job_id}...")
        while True:
            batch = self._client.messages.batches.retrieve(job_id)
            status = batch.processing_status
            counts = batch.request_counts
            print(
                f"  status={status} | "
                f"processing={counts.processing} succeeded={counts.succeeded} "
                f"errored={counts.errored}"
            )
            if status == "ended":
                break
            if status in ("canceling", "canceled", "expired"):
                print(f"WARNING: Batch status is {status!r} — results may be partial")
                break
            time.sleep(self._poll_interval)

        # Stream results
        results: list[RawResult] = []
        for item in self._client.messages.batches.results(job_id):
            date_key = cid_map.get(item.custom_id, item.custom_id)
            if item.result.type == "succeeded":
                results.append(self._result(date_key, item.result.message))
            else:
                results.append(
                    RawResult(
                        date_key=date_key,
                        error=f"batch_result_{item.result.type}: {str(item.result)[:120]}",
                    )
                )
        return results

    def generate_one(self, request: BatchRequest) -> RawResult:
        """Direct API call for repair/fallback — not a batch."""
        try:
            response = self._client.messages.create(**self._params(request))
            return self._result(request.date_key, response)
        except Exception as e:
            return RawResult(date_key=request.date_key, error=str(e))


# ─────────────────────────────────────────────────────────────────────────────
# Gemini adapter  (native Batch API)
# ─────────────────────────────────────────────────────────────────────────────


class GeminiBatchAdapter(BaseAdapter):
    """
    Uses Gemini Batch API via google-genai SDK.
    submit()  → uploads JSONL via File API, calls client.batches.create(),
                returns real batch job name as job_id
    collect() → polls client.batches.get() until COMPLETED/FAILED,
                downloads and parses output JSONL, returns list[RawResult]
    generate_one() → direct generate_content() call for repair
    """

    def __init__(self, provider_cfg: dict, model_alias: str):
        super().__init__(provider_cfg, model_alias)
        try:
            from google import genai as _genai
            from google.genai import types as _types
        except ImportError:
            raise ImportError("Run: uv sync")
        self._genai = _genai
        self._types = _types
        self._client = _genai.Client(api_key=self._api_key)
        self._poll_interval = provider_cfg["defaults"].get("poll_interval_seconds", 120)

    # ── JSONL builder ─────────────────────────────────────────────────────

    @staticmethod
    def _to_jsonl_line(request: BatchRequest) -> str:
        """
        Format one BatchRequest as a Gemini Batch API JSONL line.
        Official shape: {"key": "...", "request": {"contents": [{"parts": [{"text": "..."}], "role": "user"}]}}
        """
        record = {
            "key": request.custom_id,
            "request": {
                "contents": [
                    {
                        "parts": [{"text": request.prompt}],
                        "role": "user",
                    }
                ],
                "generationConfig": {
                    "maxOutputTokens": request.max_tokens,
                },
            },
        }
        return json.dumps(record, ensure_ascii=False)

    # ── submit ────────────────────────────────────────────────────────────

    def submit(self, requests: list[BatchRequest]) -> str:
        import tempfile

        # 1. Write JSONL to temp file
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".jsonl",
            delete=False,
            encoding="utf-8",
            prefix="gemini_batch_",
        ) as tmp:
            for r in requests:
                tmp.write(self._to_jsonl_line(r) + "\n")
            tmp_path = tmp.name

        print(f"INFO: JSONL written — {len(requests)} lines → {tmp_path}")

        # 2. Upload via File API
        print("INFO: Uploading JSONL to Gemini File API...")
        uploaded_file = self._client.files.upload(
            file=tmp_path,
            config=self._types.UploadFileConfig(mime_type="application/jsonl"),
        )
        print(
            f"INFO: File uploaded — URI: {uploaded_file.uri}  name: {uploaded_file.name}"
        )

        # 3. Create batch job — src must be the file name ("files/<id>"), not the URI
        job = self._client.batches.create(
            model=self._model_id,
            src=uploaded_file.name,
            config=self._types.CreateBatchJobConfig(
                display_name=f"devocionales_{requests[0].date_key[:7]}_{len(requests)}req",
            ),
        )
        print(f"INFO: Gemini batch submitted — job name: {job.name}")
        print(f"INFO: State: {job.state}")
        return job.name  # job_id = job.name (e.g. "batches/123456789")

    # ── collect ───────────────────────────────────────────────────────────

    def collect(self, job_id: str, requests: list[BatchRequest]) -> list[RawResult]:
        # Build lookup: custom_id → date_key
        cid_map = {r.custom_id: r.date_key for r in requests}

        # Poll until terminal state.
        # IMPORTANT: job.state is a JobState enum — use .name to get the string,
        # not str() which produces "JobState.JOB_STATE_SUCCEEDED" (never matches).
        TERMINAL = {
            "JOB_STATE_SUCCEEDED",
            "JOB_STATE_FAILED",
            "JOB_STATE_CANCELLED",
            "JOB_STATE_EXPIRED",
        }
        print(f"INFO: Polling Gemini batch {job_id} every {self._poll_interval}s...")
        while True:
            job = self._client.batches.get(name=job_id)
            state = job.state.name  # ← .name, not str()
            counts = getattr(job, "request_counts", None)
            count_str = ""
            if counts:
                count_str = (
                    f" | total={getattr(counts, 'total', '?')} "
                    f"completed={getattr(counts, 'completed', '?')} "
                    f"failed={getattr(counts, 'failed', '?')}"
                )
            print(f"  state={state}{count_str}")
            if state in TERMINAL:
                break
            time.sleep(self._poll_interval)

        if job.state.name != "JOB_STATE_SUCCEEDED":
            print(
                f"WARNING: Batch ended with state {job.state.name} — results may be partial"
            )

        # Per official docs: dest.file_name holds the result file name (e.g. "files/abc123").
        # client.files.download(file=<name_string>) returns raw bytes directly.
        dest = getattr(job, "dest", None)
        if dest is None:
            print("ERROR: No dest field on completed job — cannot retrieve results")
            return [
                RawResult(date_key=r.date_key, error="no_output_dest") for r in requests
            ]

        result_file_name = getattr(dest, "file_name", None)
        if not result_file_name:
            print(f"ERROR: dest.file_name is empty — dest={dest!r}")
            return [
                RawResult(date_key=r.date_key, error="no_output_file_name")
                for r in requests
            ]

        print(f"INFO: Downloading output from {result_file_name}...")

        import tempfile

        # files.download() returns bytes — write directly to temp file
        content: bytes = self._client.files.download(file=result_file_name)
        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".jsonl", delete=False, prefix="gemini_out_"
        ) as out_tmp:
            out_tmp.write(content)
            out_path = out_tmp.name

        print(f"INFO: Output downloaded → {out_path}")

        # Parse output JSONL
        results: list[RawResult] = []
        missing_keys = set(cid_map.keys())

        with open(out_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError as e:
                    print(f"WARNING: Could not parse output line: {e}")
                    continue

                key = obj.get("key", "")
                date_key = cid_map.get(key, key)
                missing_keys.discard(key)

                # Check for API-level error in this line
                response_obj = obj.get("response", {})
                error_obj = obj.get("error")
                if error_obj:
                    results.append(
                        RawResult(
                            date_key=date_key,
                            error=f"gemini_error: {error_obj}",
                        )
                    )
                    continue

                # Extract text from response
                try:
                    text = response_obj["candidates"][0]["content"]["parts"][0][
                        "text"
                    ].strip()
                    if not text:
                        results.append(RawResult(date_key=date_key, error="empty_text"))
                    else:
                        results.append(RawResult(date_key=date_key, raw_text=text))
                except (KeyError, IndexError, TypeError) as e:
                    results.append(
                        RawResult(
                            date_key=date_key,
                            error=f"parse_response_error: {e} | raw: {str(obj)[:120]}",
                        )
                    )

        # Any keys not present in output file
        for missing_key in missing_keys:
            date_key = cid_map.get(missing_key, missing_key)
            print(f"WARNING: No output for key {missing_key!r} ({date_key})")
            results.append(RawResult(date_key=date_key, error="missing_from_output"))

        print(f"INFO: Parsed {len(results)} results from output JSONL")
        return results

    # ── generate_one (repair) ─────────────────────────────────────────────

    def generate_one(self, request: BatchRequest) -> RawResult:
        """Direct generate_content() call for repair — not a batch."""
        try:
            response = self._client.models.generate_content(
                model=request.model_id,
                contents=request.prompt,
                config=self._types.GenerateContentConfig(
                    max_output_tokens=request.max_tokens,
                ),
            )
            text = response.text.strip() if response.text else ""
            if not text:
                return RawResult(date_key=request.date_key, error="empty response")
            return RawResult(date_key=request.date_key, raw_text=text)
        except Exception as e:
            return RawResult(date_key=request.date_key, error=str(e))


# ─────────────────────────────────────────────────────────────────────────────
# Fireworks adapter  (real batch API — account-scoped datasets/batchInferenceJobs)
# ─────────────────────────────────────────────────────────────────────────────


class FireworksAdapter(BaseAdapter):
    """
    Uses batch_common.BatchClient, which speaks Fireworks' actual batch API:
    account-scoped datasets + batchInferenceJobs — NOT the OpenAI-shaped
    /files + /batches endpoints an earlier version of this adapter used (that
    shape was proven wrong by a real 404 against the live API; see
    batch_common/fireworks_template.py for the confirmed request/response shapes).

    submit()  → create_dataset, upload input JSONL, create output dataset,
                submit the batchInferenceJob. Returns job_id.
    collect() → poll(job_id) until JOB_STATE_COMPLETED, download the output
                dataset, parse each result line into a RawResult.
    """

    def __init__(self, provider_cfg: dict, model_alias: str):
        super().__init__(provider_cfg, model_alias)
        from batch_common import BatchClient, BatchProviderConfig

        account_id_env_var = provider_cfg.get("account_id_env_var")
        if not account_id_env_var:
            raise ValueError(
                "Fireworks batch requires 'account_id_env_var' in providers.yml "
                "(its batch API is account-scoped: accounts/{id}/datasets/...)."
            )

        cfg = BatchProviderConfig(
            provider_id="fireworks",
            base_url=provider_cfg.get("base_url", "https://api.fireworks.ai/v1"),
            model=self._model_id,
            env_var=provider_cfg["api_key_env"],
            account_id_env_var=account_id_env_var,
            extra_body=self._model_cfg.get("extra_body"),
        )
        self._client = BatchClient(cfg)
        self._poll_interval = provider_cfg["defaults"].get("poll_interval_seconds", 30)
        self._timeout = provider_cfg["defaults"].get("timeout_seconds", 86_400)

    def submit(self, requests: list[BatchRequest]) -> str:
        import tempfile

        from batch_common import chat_request_record, write_jsonl

        # Fireworks dataset/job IDs must be lowercase a-z, 0-9, and hyphen only
        # (confirmed by a real 400 "invalid dataset ID" on an underscore-
        # containing timestamp) — %Y%m%d-%H%M%S, not %Y%m%d_%H%M%S.
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        job_id = f"devocionales-{requests[0].date_key[:7]}-{ts}"
        input_dataset_id = f"{job_id}-in"
        output_dataset_id = f"{job_id}-out"

        records = (
            chat_request_record(
                custom_id=r.custom_id,
                messages=[{"role": "user", "content": r.prompt}],
                max_tokens=r.max_tokens,
                temperature=0.7,
                response_format={"type": "json_object"},
            )
            for r in requests
        )
        tmp_path = Path(tempfile.mkstemp(suffix=".jsonl", prefix="fireworks_batch_")[1])
        write_jsonl(tmp_path, records)

        print(
            f"INFO: Fireworks batch JSONL written — {len(requests)} lines → {tmp_path}"
        )
        self._client.create_dataset(input_dataset_id, example_count=len(requests))
        self._client.upload(input_dataset_id, tmp_path)
        # output_dataset_id is just a chosen name passed to submit() below —
        # Fireworks creates that dataset itself when the job runs. Calling
        # create_dataset() on it ourselves first was wrong (confirmed by a
        # real 400 "output dataset ... is already created") and doesn't match
        # the proven LangGraph reference flow, which never pre-creates it.
        # system_prompt shared across the whole batch (same for every request
        # here — see BatchRequest.system_prompt) is passed once at job level
        # instead of being repeated in every dataset line, so it's cached
        # across all requests rather than billed on every one.
        self._client.submit(
            input_dataset_id=input_dataset_id,
            output_dataset_id=output_dataset_id,
            system_prompt=requests[0].system_prompt,
            job_id=job_id,
            max_tokens=self._max_tokens,
        )
        print(f"INFO: Fireworks batch job submitted — job_id: {job_id}")
        # job_id alone isn't enough to download results later — collect() needs
        # the output dataset id too, so encode both in the returned string.
        return f"{job_id}::{output_dataset_id}"

    def collect(self, job_id: str, requests: list[BatchRequest]) -> list[RawResult]:
        import tempfile

        real_job_id, output_dataset_id = job_id.split("::", 1)

        print(f"INFO: Polling Fireworks batch {real_job_id}...")
        self._client.poll(
            real_job_id, interval=self._poll_interval, timeout=self._timeout
        )

        dest_dir = Path(tempfile.mkdtemp(prefix="fireworks_results_"))
        print(f"INFO: Downloading results → {dest_dir}")
        result_files = self._client.download(output_dataset_id, dest_dir)

        cid_map = {r.custom_id: r.date_key for r in requests}
        results: list[RawResult] = []
        missing = set(cid_map.keys())

        for result_file in result_files:
            with open(result_file, encoding="utf-8") as f:
                for lineno, line in enumerate(f, 1):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError as e:
                        print(f"WARNING: Skipping malformed line {lineno}: {e}")
                        continue

                    custom_id = obj.get("custom_id", "")
                    date_key = cid_map.get(custom_id, custom_id)
                    missing.discard(custom_id)

                    error_obj = obj.get("error")
                    if error_obj:
                        results.append(
                            RawResult(
                                date_key=date_key,
                                error=f"fireworks_batch_error: {error_obj}",
                            )
                        )
                        continue

                    try:
                        body = obj.get("response", obj)
                        text = body["choices"][0]["message"]["content"].strip()
                        if not text:
                            results.append(
                                RawResult(date_key=date_key, error="empty_content")
                            )
                        else:
                            results.append(RawResult(date_key=date_key, raw_text=text))
                    except (KeyError, IndexError, TypeError) as e:
                        results.append(
                            RawResult(
                                date_key=date_key,
                                error=f"parse_error: {e} | raw: {str(obj)[:120]}",
                            )
                        )

        for missing_cid in missing:
            date_key = cid_map.get(missing_cid, missing_cid)
            print(f"WARNING: No result line for custom_id={missing_cid!r} ({date_key})")
            results.append(RawResult(date_key=date_key, error="missing_from_results"))

        print(f"INFO: Parsed {len(results)} results from {len(result_files)} file(s)")
        return results

    def generate_one(self, request: BatchRequest) -> RawResult:
        raise NotImplementedError(
            "Fireworks batch has no single-request repair path — its API is "
            "batch-only (datasets + batchInferenceJobs). Re-submit a small "
            "batch (--limit 1) for repair instead."
        )


# ─────────────────────────────────────────────────────────────────────────────
# Factory
# ─────────────────────────────────────────────────────────────────────────────

_ADAPTER_MAP: dict[str, type[BaseAdapter]] = {
    "anthropic": AnthropicAdapter,
    "gemini": GeminiBatchAdapter,
    "fireworks": FireworksAdapter,
}


def load_adapter(provider: str, model_alias: str | None = None) -> BaseAdapter:
    """
    Load the adapter for `provider` using `model_alias`.
    If model_alias is None, uses the provider's default model.

    Example:
        adapter = load_adapter("gemini", "gemini-2.0-flash")
        adapter = load_adapter("anthropic")   # uses default model
    """
    cfg = _load_providers_config()
    if provider not in cfg:
        available = list(cfg.keys())
        raise ValueError(f"Unknown provider {provider!r}. Available: {available}")

    provider_cfg = cfg[provider]
    alias = model_alias or provider_cfg["defaults"]["model"]

    if alias not in provider_cfg["models"]:
        available = list(provider_cfg["models"].keys())
        raise ValueError(
            f"Unknown model alias {alias!r} for provider {provider!r}. "
            f"Available: {available}"
        )

    cls = _ADAPTER_MAP.get(provider)
    if cls is None:
        raise NotImplementedError(f"No adapter implemented for provider {provider!r}")

    return cls(provider_cfg, alias)


def list_providers() -> dict[str, list[str]]:
    """Returns {provider: [model_alias, ...]} for all configured providers."""
    cfg = _load_providers_config()
    return {p: list(v["models"].keys()) for p, v in cfg.items()}
