# Hindi HIOV 2027 — handoff (saved 2026-12-22)

## State
- 366 of 366 days (complete): August (Sonnet low writer), September 2027 to July 2028 (Opus low writer).
  Annual files HIOV and HERV built (HERV: same reflexion/oracion, texts from seed_hi_HERV_for_2027.json;
  2027-12-01 cites Acts 14:21-22 because HERV merges the two verses). Published via devocionales-json #151.
  The annual files are the source of truth now; the raw_*.json monthly files are working copies.
- PR: develop4God/DevocionalesAPI #53, branch `claude/hindi-pilot-2027`, not merged.
- Ledger: develop4God/devocionales-ai-review, branch `claude/cool-davinci-ugles2`,
  `LangGraph/data/checkpoints/2027_hi_findings_review.jsonl` (force-added; folder is gitignored).
- No Hindi speaker available; quality rests on model critics and script checks.

## Prayer form (decided)
Use करें/दें, as readers know it from 2025 and 2026. August prayers were converted.

## Closing phrase (confirmed)
Every prayer ends with exactly "यीशु के नाम में, आमीन।" ("In Jesus' name, amen"). It is also the
most common ending in the 2025 and 2026 HIOV corpus (about 3 in 4 prayers). All 61 days use it.

## Writer (one agent per month, Opus, low effort)
Seed: `seed_generation/2027/seeds/HI/seed_hi_HIOV_for_2027.json` (use versiculo.cita and .texto).
The agent saves one JSON per day with keys `reflexion`, `oracion`; no scripts that generate text.
Add: "vary how reflections open and close, the everyday examples used, and how prayers
address God. Do not reuse a sentence across days."

Per-day prompt:

```
You are a devoted biblical devotional writer. Write a christian devotional in HI based on the key verse: "<cita>".

Verse text: <texto>

Write in a simple, warm, pastoral tone. Return ONLY a valid JSON object with these exact keys:

- `reflexion`: contextualized reflection on the verse (1250-2000 characters, in hi). Aim for about 310 words in total (never fewer than 260), written as 3 short paragraphs separated by a blank line.

- `oracion`: Prayer on the devotional theme (430-1020 characters, 100% in hi), MUST end with the standard closing phrase meaning 'in the name of Jesus, amen', translated into hi — do not output those words in English. Write this closing phrase exactly ONCE, as the very last words of the prayer.

RULES:
- ALL text MUST be 100% in hi — no language mixing.
- Do NOT include transliterations, romanizations, or text in parentheses.
- Feel free to open the reflection in a way that fits the verse's own tone, rather than a standard formula.
- In the prayer, address God with आप, never तू.
- Write the prayer in the first person plural, हम.
- Avoid wording that assumes the reader's gender.
- In the reflection, refer to God and Jesus in the third person singular (वह, करता है), as the verse text does.
- Let the reflection end in the way that suits the verse; it does not have to be a task for today.
- End the prayer with exactly: यीशु के नाम में, आमीन।
- Outside quoted verses, write लिए, not लिये.
- In the prayer, make requests with the करें / दें form.
```

The owner is fine with occasional "not X but Y" constructions and slightly short prayers.

## After generating
1. Build entries with `ContentBuilder` and `save_output` from `shared/generation_core.py`.
2. Script checks: lengths, 3 paragraphs, no Latin letters, exact closing, no तू/मैं in prayers,
   repeated openings and sentences.
3. One Opus critic (fresh agent, report only, JSONL with date, field, quoted_text, category,
   severity, explanation, replacement_text). Triage before applying.
4. Run devocionales-json `devocionales_scripts/devocionales_master_validator.py` on a temporary
   copy (needs `bible-resolver` from develop4God/bible_versions and an index.json entry).
   Baseline: 9 errors (8 other versions missing 2027, plus this file's incomplete date range).
5. Commit, push, add ledger rows, update the PR description.

## Cost seen per month (Opus writer and critic)
Writer 121k-126k tokens; critic 141k-145k. Months can run in parallel (two tested).

## Recurring error to watch
आपका/आपकी used where अपना/अपनी is needed, in prayers (7 times in November).
The owner is fine with some repeated formulas.
