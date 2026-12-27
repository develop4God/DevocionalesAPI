# Filipino ASND 2027 — handoff (saved 2026-12-27)

## State
- `Devocional_year_2027_fil_ASND.json`: 366 of 366 days (2027-08-01 to 2028-07-31), generated locally
  with Ollama `gemma4:26b` by `generate_from_seed.py`.
- Checked: verse citation and para_meditar match the seed; no empty reflection or prayer.
- Fixed: 3 prayers ended in "amene" instead of "Amen" (2027-08-13, 2027-10-08, 2028-05-08).
- PR: develop4God/DevocionalesAPI #54, branch `data/fil-2027-seeds`.
- MBB05 has seeds only; no annual file yet.

## Language review (in progress, not applied)
- Repo devocionales-ai-review, `LangGraph/`, role `native_reader_batch_fil` (standard Filipino per KWF,
  not Tagalog purism; uncommitted addition to `config/roles.yml`).
- 7 workers, `groq_qwen3_8_27b_low` and `_fallback1..6`, shards 1/7..7/7, fields reflexion,oracion (732 items).
- Ledger (local, gitignored): `data/checkpoints/2027_fil_asnd_qwenlow_review_ledger.jsonl`.
- To resume: rerun `scripts/run_live_validation.py` with the same ledger, shard and provider per worker.
- The ledger's corpus file is the generator output
  `seed_generation/data/output/fil_ASND/raw_fil_ASND_gemma4-26b_20261227_033400.json`, not the annual file here.

## Triage notes
- Review rejected findings (`is_valid: false`) too: in a planted-error test the critic rejected a real typo.
- Findings are not applied to the annual file. No human Filipino review yet.
