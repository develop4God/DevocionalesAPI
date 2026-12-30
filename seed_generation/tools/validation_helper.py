import json
import re
from pathlib import Path

# ── thresholds ────────────────────────────────────────────────────────────────
REFLEXION_MIN = 800
ORACION_MIN = 150

from seed_generation.shared.prayer_ending import ends_with_any

_PRAYER_ENDINGS_PATH = Path(__file__).parent / ".." / "shared" / "prayer_endings.json"
_PRAYER_ENDINGS: dict = {}


def _load_prayer_endings() -> dict:
    global _PRAYER_ENDINGS
    if _PRAYER_ENDINGS:
        return _PRAYER_ENDINGS
    try:
        with open(_PRAYER_ENDINGS_PATH, encoding="utf-8") as f:
            data = json.load(f)
        _PRAYER_ENDINGS = {k: v for k, v in data.items() if not k.startswith("_")}
    except Exception:
        _PRAYER_ENDINGS = {}
    return _PRAYER_ENDINGS


# ── Amén normalizer ───────────────────────────────────────────────────────────
# ── validator (with Amén fix applied) ─────────────────────────────────────────
def run_checks(oracion: str, reflexion: str, lang: str = "de") -> list[str]:
    issues = []
    endings = _load_prayer_endings().get(lang, ["Amen"])

    # 1. Min length
    if len(reflexion.strip()) < REFLEXION_MIN:
        issues.append(f"reflexion too short: {len(reflexion.strip())} chars")
    if len(oracion.strip()) < ORACION_MIN:
        issues.append(f"oracion too short: {len(oracion.strip())} chars")

    # 2. Ends with Amen (accent-normalised)
    if not ends_with_any(oracion, endings):
        issues.append(f"does not end with Amen: '{oracion.strip()[-20:]}'")

    # 3. Double Amen artifact
    tail_matches = list(re.finditer(r"\bAm[eé]n\b", oracion[-120:], re.IGNORECASE))
    if len(tail_matches) >= 2:
        issues.append("double Amen artifact in closing")

    # 4. Consecutive duplicate words — oracion
    words = oracion.split()
    for i in range(len(words) - 1):
        w1 = words[i].strip(".,;:!?").lower()
        w2 = words[i + 1].strip(".,;:!?").lower()
        if w1 == w2 and len(w1) > 2:
            issues.append(
                f"consecutive duplicate in oracion: '{words[i]} {words[i + 1]}'"
            )
            break

    # 5. Consecutive duplicate words — reflexion
    words = reflexion.split()
    for i in range(len(words) - 1):
        w1 = words[i].strip(".,;:!?").lower()
        w2 = words[i + 1].strip(".,;:!?").lower()
        if w1 == w2 and len(w1) > 2:
            issues.append(
                f"consecutive duplicate in reflexion: '{words[i]} {words[i + 1]}'"
            )
            break

    return issues


def validate_progress_json(json_path: str):
    path = Path(json_path)

    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    lang_data = data.get("data", {})
    entries = {}
    for lang, dates in lang_data.items():
        for date_key, devo_list in dates.items():
            if devo_list:
                entries[date_key] = devo_list[0]
    print(f"Entries to validate: {len(entries)}\n{'=' * 60}")

    failed = {}
    for date, entry in sorted(entries.items()):
        oracion = entry.get("oracion", "")
        reflexion = entry.get("reflexion", "")
        lang = entry.get("language", "de")
        issues = run_checks(oracion, reflexion, lang)
        if issues:
            failed[date] = {"id": entry.get("id"), "issues": issues}

    print(f"\nResults: {len(entries) - len(failed)}/{len(entries)} passed\n")
    if failed:
        print(f"{'=' * 60}\nFAILED ENTRIES ({len(failed)})\n{'=' * 60}")
        for date, info in failed.items():
            print(f"\n❌ {date} — {info['id']}")
            for issue in info["issues"]:
                print(f"   • {issue}")
    else:
        print("✅ ALL ENTRIES PASSED")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python validation_helper.py <path_to_progress_json>")
        sys.exit(1)
    validate_progress_json(sys.argv[1])
