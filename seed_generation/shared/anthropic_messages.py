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


@dataclass
class Reply:
    """A parsed Claude reply: either `text` or `error` is set."""

    text: str | None
    error: str | None
    stop_reason: str | None
    usage: dict


def build_params(
    model: str, max_tokens: int, prompt: str, effort: str | None = None
) -> dict:
    """Request params. No sampling or thinking fields: current models reject them."""
    params = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    if effort:
        params["output_config"] = {"effort": effort}
    return params


def parse_message(message) -> Reply:
    """Join the text blocks (thinking blocks come first on current models)."""
    usage = {
        "input_tokens": message.usage.input_tokens,
        "output_tokens": message.usage.output_tokens,
    }
    stop = message.stop_reason
    text = "".join(b.text for b in message.content if b.type == "text").strip()
    if stop in ("max_tokens", "refusal"):
        return Reply(None, f"stop_reason_{stop}", stop, usage)
    if not text:
        return Reply(None, f"no_text_block (stop_reason={stop})", stop, usage)
    return Reply(text, None, stop, usage)


def cost_usd(usage: dict, model_cfg: dict, batch: bool = False) -> float:
    """Cost of `usage` at the model's standard prices, halved for batch."""
    total = (
        usage.get("input_tokens", 0) * model_cfg["cost_input_per_mtok"]
        + usage.get("output_tokens", 0) * model_cfg["cost_output_per_mtok"]
    ) / 1_000_000
    return total * _BATCH_DISCOUNT if batch else total
