"""
generation_core.py
───────────────────
Provider-agnostic shared logic for seed-driven devotional generation.

Extracted from the duplicated code in client_generate_from_seed.py,
client_generate_from_seed_claude.py, and test_generate_ollama.py:
ContentBuilder, checkpoint load/save/delete, and save_output were
each reimplemented identically in all three files. This module is the
single source of truth going forward.

Provider-specific generation (the actual model call) is NOT here — see
the Generator protocol below. Each provider implements generate(prompt)
-> str and plugs into this shared pipeline.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Protocol

from seed_generation.shared.id_integrity import id_has_language
from seed_generation.shared.language_length_bounds import get_length_bounds

_TAGS_MASTER_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tags_master.json"
)
_tags_master_cache: dict | None = None


def _load_tags_master() -> dict:
    global _tags_master_cache
    if _tags_master_cache is None:
        with open(_TAGS_MASTER_PATH, encoding="utf-8") as f:
            _tags_master_cache = json.load(f)["tags"]
    return _tags_master_cache


_ID_CODES_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "id_codes.json"
)


@lru_cache(maxsize=1)
def _load_id_codes() -> dict:
    with open(_ID_CODES_PATH, encoding="utf-8") as f:
        return json.load(f)


def _id_version(version: str, lang: str) -> str:
    """Swap the version name for its Latin code, where lang has one."""
    codes = _load_id_codes().get(lang)
    if not codes:
        return version
    if version not in codes["versions"]:
        raise DevotionalValidationError(f"no id code for {version!r} ({lang})")
    return codes["versions"][version]


def _normalize_tag(tag: str) -> str:
    return re.sub(r"[\s\-']", "", tag).lower()


def translate_tags(tags: list, lang: str) -> list:
    if lang == "en":
        return tags
    tags_master = _load_tags_master()
    translated = []
    for tag in tags:
        entry = tags_master.get(_normalize_tag(tag))
        translated.append(entry[lang] if entry and lang in entry else tag)
    return translated


def build_devotional_seed_entry(
    cita: str, texto: str, para_meditar: list, tags: list
) -> dict:
    return {
        "versiculo": {"cita": cita, "texto": texto},
        "para_meditar": para_meditar,
        "tags": tags,
    }


# =============================================================================
# PROMPT + PARSING — verified working with the local Ollama/gemma4 pipeline
# (test_generate_ollama.py). This is the tested prompt, not pipeline_shared's
# newer, unvalidated-against-Ollama prompt — keep them separate.
# =============================================================================


def build_prompt(
    verse_cita: str,
    lang: str,
    verse_texto: str | None = None,
    topic: str | None = None,
    lang_label: str | None = None,
) -> str:
    """The devotional prompt. The optional arguments only add to it: with none of
    them the text is exactly what the local models were tested with."""
    header_label = lang_label or lang.upper()
    return "\n\n".join(
        [
            f"You are a devoted biblical devotional writer. "
            f'Write a christian devotional in {header_label} based on the key verse: "{verse_cita}".'
            f"{_verse_context(verse_texto, topic)}",
            *_instructions(lang, lang_label or lang),
        ]
    )


def build_prompt_parts(
    verse_cita: str,
    lang: str,
    verse_texto: str | None = None,
    topic: str | None = None,
    lang_label: str | None = None,
) -> tuple[str, str]:
    """build_prompt split into (fixed instructions, this verse), so that a provider
    can cache the part that is identical for every day of a language."""
    header_label = lang_label or lang.upper()
    system = "\n\n".join(
        [
            f"You are a devoted biblical devotional writer. "
            f"Write a christian devotional in {header_label} based on the key verse "
            f"given by the user.",
            *_instructions(lang, lang_label or lang),
        ]
    )
    user = f'Key verse: "{verse_cita}"{_verse_context(verse_texto, topic)}'
    return system, user


def _verse_context(verse_texto: str | None, topic: str | None) -> str:
    # Passing the verse text stops the model quoting the edition from memory.
    text = f"\n\nVerse text: {verse_texto}" if verse_texto else ""
    if topic:
        text += f"\n\nSuggested theme: {topic}."
    return text


def _instructions(lang: str, label: str) -> list[str]:
    bounds = get_length_bounds(lang)
    return [
        "Write in a simple, warm, pastoral tone. "
        + (
            "State ideas affirmatively — express what is true and present, "
            "not what is absent, false, or being denied. "
            "Avoid 'not X, but Y' style contrast constructions,"
            if bounds.avoid_contrast_rule
            else ""
        )
        + "Return ONLY a valid JSON object with these exact keys:",
        f"- `reflexion`: contextualized reflection on the verse "
        f"({bounds.reflexion_min}-{bounds.reflexion_max} characters, in {label})."
        + (f" {bounds.style_hint}" if bounds.style_hint else ""),
        f"- `oracion`: Prayer on the devotional theme "
        f"({bounds.oracion_min}-{bounds.oracion_max} characters, 100% in {label}), "
        + (
            "MUST end with the standard closing phrase 'in the name of Jesus, amen', "
            "written in English. "
            if lang == "en"
            else f"MUST end with the standard closing phrase meaning "
            f"'in the name of Jesus, amen', translated into {label} "
            f"— do not output those words in English. "
        )
        + "Write this closing phrase exactly ONCE, as the very last words of the prayer."
        + (f" {bounds.prayer_hint}" if bounds.prayer_hint else ""),
        f"RULES:\n"
        f"- ALL text MUST be 100% in {label} — no language mixing.\n"
        f"- Do NOT include transliterations, romanizations, or text in parentheses.\n"
        f"- Feel free to open the reflection in a way that fits the verse's own tone, "
        f"rather than a standard formula.",
    ]


def parse_content(raw_text: str) -> tuple[str, str]:
    """Extract (reflexion, oracion) from raw model output. Raises ValueError on failure."""
    raw = raw_text.strip().replace("```json", "").replace("```", "").strip()
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        raise ValueError("No JSON object found in model response")
    data = json.loads(match.group())
    reflexion = data.get("reflexion", "").strip()
    oracion = data.get("oracion", "").strip()
    if not reflexion or not oracion:
        raise ValueError("Empty reflexion or oracion in model response")
    return reflexion, oracion


# =============================================================================
# GENERATOR INTERFACE — the one seam providers plug into
# =============================================================================


class Generator(Protocol):
    """Anything that turns a prompt into raw model text implements this."""

    def generate(self, prompt: str) -> str: ...


# =============================================================================
# DEVOTIONAL BUILDER
# =============================================================================


def build_versiculo_string(cita: str, texto: str, version: str) -> str:
    return cita + " " + version + ': "' + texto + '"'


def build_devotional_id(cita: str, version: str, date: str, lang: str) -> str:
    """Id = book+chapter+verses + version + YYYYMMDD (+ language code).

    From LANGUAGE_ID_FROM_DATE on, languages listed in id_codes.json use a Latin
    version code, and the language suffix keeps ids unique across
    language files that share a version code and spell a book alike (e.g.
    es/NVI and pt/NVI "1 Pedro"). Earlier content keeps the shipped format.
    """
    date_compact = date.replace("-", "")
    if not id_has_language(date):
        return re.sub(r"[\s:.\-]+", "", cita) + version + date_compact
    if not lang:
        raise ValueError("lang is required to build a devotional id")
    version = _id_version(version, lang)
    id_part = re.sub(r"[\s:.\-]+", "", cita)
    return id_part + version + date_compact + lang


class DevotionalValidationError(ValueError):
    pass


def check_seed_ids(seed: dict, dates: list, version: str, lang: str) -> None:
    """Fail on an entry whose id cannot be built, before a model is paid for it."""
    for date in dates:
        build_devotional_id(seed[date]["versiculo"]["cita"], version, date, lang)


class ContentBuilder:
    def __init__(
        self, date_key: str, seed_entry: dict, master_lang: str, master_version: str
    ):
        self._date = date_key
        self._seed = seed_entry
        self._lang = master_lang
        self._version = master_version
        self._fields: dict = {}

    def merge(self, fields: dict) -> "ContentBuilder":
        """fields: the format-specific generated content, e.g. {"reflexion": ..., "oracion": ...}."""
        self._fields = fields
        return self

    def _build_versiculo(self) -> str:
        cita = self._seed["versiculo"]["cita"]
        texto = self._seed["versiculo"]["texto"]
        return build_versiculo_string(cita, texto, self._version)

    def _build_id(self) -> str:
        cita = self._seed["versiculo"]["cita"]
        return build_devotional_id(cita, self._version, self._date, self._lang)

    def _extract_tags(self) -> list:
        tags = self._seed.get("tags", [])
        if not isinstance(tags, list) or not tags:
            return ["devotional", "fe"]
        if self._lang == "en":
            return tags
        tags_master = _load_tags_master()
        translated = []
        for tag in tags:
            entry = tags_master.get(_normalize_tag(tag))
            translated.append(
                entry[self._lang] if entry and self._lang in entry else tag
            )
        return translated

    def validate(self) -> None:
        errors = []
        if not self._seed.get("versiculo", {}).get("cita"):
            errors.append("cita missing")
        if not self._seed.get("versiculo", {}).get("texto"):
            errors.append("texto missing")
        if not self._seed.get("para_meditar"):
            errors.append("para_meditar empty")
        if errors:
            raise DevotionalValidationError("[" + self._date + "] " + "; ".join(errors))

    def build(self) -> dict:
        self.validate()
        return {
            "id": self._build_id(),
            "date": self._date,
            "language": self._lang,
            "version": self._version,
            "versiculo": self._build_versiculo(),
            "para_meditar": self._seed["para_meditar"],
            "tags": self._extract_tags(),
            **self._fields,
        }


# =============================================================================
# CHECKPOINT
# =============================================================================

_SAFE_IDENTIFIER_CHAR_RE = re.compile(r"[A-Za-z0-9._-]")


def slugify_identifier(value: str) -> str:
    """Turn an external value (e.g. a --model tag) into a filesystem-safe identifier.

    Each character outside [A-Za-z0-9._-] is replaced by its hex code point
    (e.g. ":" -> "-3a-"), not collapsed to a shared placeholder — collapsing
    distinct unsafe characters to the same replacement lets two different
    external values collide onto the same identifier (e.g. "a:b" and "a/b"
    both becoming "a-b"), which would silently merge two runs' checkpoints.
    This is the single point every external value must pass through before
    becoming part of a filename — do not string-interpolate a raw external
    value into a path anywhere else.
    """
    return "".join(
        c if _SAFE_IDENTIFIER_CHAR_RE.match(c) else f"-{ord(c):x}-" for c in value
    )


def checkpoint_path_for(output_dir: str, provider: str, model: str | None) -> str:
    """The one place a (provider, model) pair maps to its checkpoint file path.

    Both the generator (to load/save) and any status/inspection tooling (to
    find a checkpoint without running generation) must compute this the same
    way — a second, slightly-different f-string for the same path is exactly
    the kind of drift that causes a checkpoint to silently go "missing".
    """
    return os.path.join(
        output_dir,
        f"generate_from_seed_checkpoint_{slugify_identifier(model or provider)}.json",
    )


def pending_dates(all_dates: list[str], completed: dict) -> list[str]:
    """Dates from all_dates not yet present in completed, order preserved.

    Resume must be content-based (skip by key), not position-based (skip by
    count) — completed entries are not guaranteed to be an exact chronological
    prefix of all_dates across arbitrary runs.
    """
    return [d for d in all_dates if d not in completed]


def checkpoint_status(
    checkpoint_file: str, total: int | None = None, seed_path: str | None = None
) -> dict | None:
    """Read a checkpoint's progress without starting generation.

    Returns None if no checkpoint file exists at that path. Otherwise a dict
    with the checkpoint's own metadata (provider, model, seed_path, done
    count) always populated. total/seed_path are optional — pass them when
    you already know what you're about to run against, to also get
    pending/seed_matches computed; a discovery tool that doesn't know either
    in advance (e.g. scanning many checkpoints) can call this with neither,
    and pending/seed_matches simply come back None.
    """
    data = CheckpointStore(checkpoint_file).load()
    if data is None:
        return None
    done = data["completed_count"]
    return {
        "checkpoint_file": checkpoint_file,
        "done": done,
        "pending": (total - done) if total is not None else None,
        "total": total,
        "seed_matches": (data.get("seed_path") == seed_path)
        if seed_path is not None
        else None,
        "checkpoint_seed_path": data.get("seed_path"),
        "provider": data.get("provider"),
        "model": data.get("model"),
        "master_lang": data.get("master_lang"),
        "master_version": data.get("master_version"),
        "output_dir": data.get("output_dir"),
        "timestamp": data.get("timestamp"),
    }


@dataclass
class CheckpointStore:
    """Checkpoint persistence for a single generation run.

    One instance per (provider, seed) combination — pass a distinct
    checkpoint_file per provider so parallel runs don't collide.
    """

    checkpoint_file: str

    def load(self) -> dict | None:
        if os.path.exists(self.checkpoint_file):
            try:
                with open(self.checkpoint_file, encoding="utf-8") as f:
                    data = json.load(f)
                print(f"INFO: Checkpoint found — {data['completed_count']} dates done")
                return data
            except (OSError, json.JSONDecodeError, KeyError) as e:
                print(f"WARNING: Could not load checkpoint: {e}")
        return None

    def save(
        self,
        completed: dict,
        count: int,
        seed_path: str,
        lang: str,
        version: str,
        output_dir: str,
        provider: str | None = None,
        model: str | None = None,
    ) -> None:
        data = {
            "completed": completed,
            "completed_count": count,
            "seed_path": seed_path,
            "master_lang": lang,
            "master_version": version,
            "output_dir": output_dir,
            "provider": provider,
            "model": model,
            "timestamp": datetime.now().isoformat(),
        }
        directory = os.path.dirname(self.checkpoint_file) or "."
        fd, tmp_path = tempfile.mkstemp(
            dir=directory, prefix=".checkpoint_", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self.checkpoint_file)
        except BaseException:
            os.remove(tmp_path)
            raise
        print(f"  checkpoint saved — {count} completed")

    def delete(self) -> None:
        if os.path.exists(self.checkpoint_file):
            try:
                os.remove(self.checkpoint_file)
            except OSError:
                pass


# =============================================================================
# OUTPUT
# =============================================================================


def save_output(
    completed: dict, lang: str, version: str, output_dir: str, suffix: str = ""
) -> str:
    """Write completed devotionals to a timestamped output JSON file.

    suffix: optional provider tag, e.g. "claude" or "ollama", inserted
    before the timestamp — mirrors the raw_<lang>_<version>_<provider>_<ts>.json
    naming already used by the provider-specific clients.
    """
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    tag = f"_{suffix}" if suffix else ""
    filename = f"raw_{lang}_{version}{tag}_{ts}.json"
    path = os.path.join(output_dir, filename)
    nested = {lang: {date: [devo] for date, devo in completed.items()}}
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"data": nested}, f, ensure_ascii=False, indent=2)
    return path
