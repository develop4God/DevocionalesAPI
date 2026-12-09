#!/usr/bin/env python3
"""
scan_checkpoint_quality.py — Read-only quality scan of a generate_from_seed checkpoint.

Flags, per entry: Latin-script leaks (non-Latin languages), consecutive duplicate
words, and a dropped negation before a contrastive word (see missing_negation.py).
Never writes to the checkpoint, so it is safe to run while generation is in progress.

Usage: python3 scripts/scan_checkpoint_quality.py <checkpoint.json> --lang hi
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from seed_generation.shared.consecutive_dup_skip import find_consecutive_duplicate
from seed_generation.shared.missing_negation import find_missing_negation

LATIN_RE = re.compile(r"[A-Za-z]+")
FIELDS = ("reflexion", "oracion")


def scan_entry(entry: dict, lang: str, check_latin: bool = True) -> list[str]:
    """Return issue strings for one checkpoint entry (empty if clean)."""
    issues = []
    for field in FIELDS:
        text = entry.get(field, "")
        if check_latin and (latin := LATIN_RE.findall(text)):
            issues.append(f"{field}: latin leak {latin}")
        if dup := find_consecutive_duplicate(text, lang):
            issues.append(f"{field}: duplicate word {dup}")
        if neg := find_missing_negation(text, lang):
            issues.append(f"{field}: missing negation: {neg[:80]}")
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("--lang", required=True)
    args = parser.parse_args()

    completed = json.loads(args.checkpoint.read_text(encoding="utf-8"))["completed"]
    flagged = 0
    for date_key, entry in completed.items():
        issues = scan_entry(entry, args.lang)
        if issues:
            flagged += 1
            print(date_key)
            for issue in issues:
                print(f"  - {issue}")
    print(f"\n{flagged}/{len(completed)} entries flagged")
    return 1 if flagged else 0


if __name__ == "__main__":
    sys.exit(main())
