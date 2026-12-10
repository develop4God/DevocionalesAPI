"""Per-entry metrics and comparison table for Ollama generation benchmarks.

Pure functions: take Ollama /api/generate response fields and the generated
text, return plain dicts, so local and remote runs are measured identically.
"""

import json
import sys

from seed_generation.shared.language_length_bounds import get_length_bounds
from seed_generation.shared.missing_negation import find_missing_negation

DAYS_PER_YEAR = 365
_NS = 1e9


def entry_metrics(
    result: dict, wall_s: float, reflexion: str, oracion: str, lang: str
) -> dict:
    eval_s = result.get("eval_duration", 0) / _NS
    tokens = result.get("eval_count", 0)
    bounds = get_length_bounds(lang)
    return {
        "parsed": True,
        "wall_s": round(wall_s, 2),
        "load_s": round(result.get("load_duration", 0) / _NS, 2),
        "prompt_eval_s": round(result.get("prompt_eval_duration", 0) / _NS, 2),
        "eval_s": round(eval_s, 2),
        "tokens": tokens,
        "tok_s": round(tokens / eval_s, 2) if eval_s else 0,
        "reflexion_chars": len(reflexion),
        "oracion_chars": len(oracion),
        "in_bounds": (
            bounds.reflexion_min <= len(reflexion) <= bounds.reflexion_max
            and bounds.oracion_min <= len(oracion) <= bounds.oracion_max
        ),
        "negation_issue": find_missing_negation(reflexion + " " + oracion, lang)
        is not None,
    }


def failed_entry_metrics(wall_s: float, error: str) -> dict:
    return {"parsed": False, "wall_s": round(wall_s, 2), "error": error}


def _mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 2) if values else 0


def summarize(rows: list[dict]) -> dict:
    ok = [r for r in rows if r["parsed"]]
    mean_wall = _mean([r["wall_s"] for r in ok])
    # Failures burn wall time but deliver nothing, so project from total time
    # per delivered entry.
    total_wall = sum(r["wall_s"] for r in rows)
    year_hours = total_wall / len(ok) * DAYS_PER_YEAR / 3600 if ok else 0
    return {
        "entries": len(rows),
        "parsed": len(ok),
        "in_bounds": sum(r["in_bounds"] for r in ok),
        "negation_issues": sum(r["negation_issue"] for r in ok),
        "mean_wall_s": mean_wall,
        "mean_tokens": _mean([r["tokens"] for r in ok]),
        "mean_tok_s": _mean([r["tok_s"] for r in ok]),
        "year_hours": round(year_hours, 1),
    }


def render_table(summaries: dict[str, dict]) -> str:
    header = (
        f"{'target':<22}{'parsed':>8}{'in_bounds':>11}{'wall_s':>9}"
        f"{'tokens':>8}{'tok/s':>8}{'year_h':>8}"
    )
    lines = [header, "-" * len(header)]
    for label, s in summaries.items():
        lines.append(
            f"{label:<22}{str(s['parsed']) + '/' + str(s['entries']):>8}"
            f"{s['in_bounds']:>11}"
            f"{s['mean_wall_s']:>9}{s['mean_tokens']:>8}{s['mean_tok_s']:>8}"
            f"{s['year_hours']:>8}"
        )
    return "\n".join(lines)


def main(paths: list[str]) -> None:
    summaries = {}
    for path in paths:
        with open(path, encoding="utf-8") as f:
            report = json.load(f)
        label = report["label"]
        if label in summaries:
            raise ValueError(
                f"duplicate label {label!r}: pass a distinct --label per run"
            )
        summaries[label] = summarize(report["rows"])
    print(render_table(summaries))


if __name__ == "__main__":
    main(sys.argv[1:])
