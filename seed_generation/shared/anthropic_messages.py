"""
anthropic_messages.py
──────────────────────
The one place that knows the shape of a Claude Messages API request and reply,
shared by the batch adapter and the sync AnthropicGenerator.
"""

from __future__ import annotations

from dataclasses import dataclass

# Batch API requests are billed at half the standard price.
_BATCH_DISCOUNT = 0.5
_CACHE_KEYS = ("cache_creation_input_tokens", "cache_read_input_tokens")


@dataclass
class Reply:
    """A parsed Claude reply: either `text` or `error` is set."""

    text: str | None
    error: str | None
    stop_reason: str | None
    usage: dict


def build_params(
    model: str,
    max_tokens: int,
    prompt: str,
    effort: str | None = None,
    system: str | None = None,
) -> dict:
    """Request params. No sampling or thinking fields: current models reject them."""
    params = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        # 1h: a batch can take longer than the default five minutes.
        cache = {"type": "ephemeral", "ttl": "1h"}
        params["system"] = [{"type": "text", "text": system, "cache_control": cache}]
    if effort:
        params["output_config"] = {"effort": effort}
    return params


def parse_message(message) -> Reply:
    """Join the text blocks (thinking blocks come first on current models)."""
    usage = {
        "input_tokens": message.usage.input_tokens,
        "output_tokens": message.usage.output_tokens,
    }
    for key in _CACHE_KEYS:
        if tokens := getattr(message.usage, key, None):
            usage[key] = tokens
    stop = message.stop_reason
    text = "".join(b.text for b in message.content if b.type == "text").strip()
    if stop in ("max_tokens", "refusal"):
        return Reply(None, f"stop_reason_{stop}", stop, usage)
    if not text:
        return Reply(None, f"no_text_block (stop_reason={stop})", stop, usage)
    return Reply(text, None, stop, usage)


def usage_report(
    model_id: str | None, rows: list[dict], model_cfg: dict, batch: bool = False
) -> dict:
    """Audit record of a run: token totals, cost and one row per request."""
    totals = {
        key: sum(row[key] for row in rows) for key in ("input_tokens", "output_tokens")
    }
    for key in _CACHE_KEYS:
        if any(key in row for row in rows):
            totals[key] = sum(row.get(key, 0) for row in rows)
    report = {"model_id": model_id, **totals, "requests": rows}
    if "cost_input_per_mtok" in model_cfg:
        report["cost_usd"] = cost_usd(totals, model_cfg, batch=batch)
    return report


def cost_usd(usage: dict, model_cfg: dict, batch: bool = False) -> float:
    """Cost of `usage` at the model's standard prices, halved for batch."""
    input_price = model_cfg["cost_input_per_mtok"]
    read_price = model_cfg.get("cost_cache_read_per_mtok", input_price * 0.1)
    total = (
        usage.get("input_tokens", 0) * input_price
        # A 1h cache write costs twice the input price.
        + usage.get("cache_creation_input_tokens", 0) * input_price * 2
        + usage.get("cache_read_input_tokens", 0) * read_price
        + usage.get("output_tokens", 0) * model_cfg["cost_output_per_mtok"]
    ) / 1_000_000
    return total * _BATCH_DISCOUNT if batch else total
