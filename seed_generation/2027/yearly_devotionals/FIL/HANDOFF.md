# Filipino ASND 2027 — handoff (saved 2026-12-27)

## State
- `Devocional_year_2027_fil_ASND.json`: 366 of 366 days (2027-08-01 to 2028-07-31), generated locally
  with Ollama `gemma4:26b` by `generate_from_seed.py`.
- Checked: verse citation and para_meditar match the seed; no empty reflection or prayer.
- Fixed: 3 prayers ended in "amene" instead of "Amen" (2027-08-13, 2027-10-08, 2028-05-08).
- PR: develop4God/DevocionalesAPI #54, branch `data/fil-2027-seeds`.

## Language review
- Findings from develop4God/devocionales-ai-review#20 are resolved (PRs #54, #55, #56). No Filipino speaker has checked the text.

## Publishing (2026-12-29)
- `Devocional_year_2027_fil_MBB05.json`: built with `tools/inject_seed_into_devocional_year.py` from the ASND
  reflections and prayers plus the MBB05 2027 seed.
