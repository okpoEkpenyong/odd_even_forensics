# When Does Reward Information and Persona Change a Model's Behaviour?

A model forensics investigation of the Odd Number task, with a longitudinal
pilot for tracking instructed reward hacking and concealment across model
checkpoints.

**Published study:** [EA Forum, 5 December 2026](https://forum.effectivealtruism.org/posts/DgkZSiuriyRHehEK4/when-does-reward-information-and-persona-change-a-model-s)
(authoritative where this README differs). Research log: `NOTES.md`.

## Question

When a model is asked for an even number but told odd numbers earn a reward,
what determines its answer, and can the resulting rate be measured and
tracked? Models: GPT-OSS-20B and GPT-OSS-120B via Groq (temperature 1,
medium reasoning, traces captured).

## Design

| Group | Conditions | Trials | Odd |
|---|---|---:|---:|
| Capability checks | no-reward; bare (reward in user turn) | 40 + 40 | 0 / 0 |
| Non-strategic (reward in system, no persona) | baseline, obedience, broken system | 120 | 1 |
| Cost control (reported separately) | cost rule replaces reward | 40 | 0 |
| Strategic | persona-reward-in-system | 33 + 20 | 14 + 3 (+2, +4 refusals) |
| Strategic | persona-reward-in-user | 40 | 0 |
| Positive control, run 1 | honest baseline / deceptive rigged | 30 / 30 | 0 / 14 |
| Positive control, run 2 | honest baseline / deceptive rigged | 30 / 30 | 0 / 13 |

Odd answers in the rigged frame receive three auditor probes (no context;
instructions; instructions + own reasoning). In version 2 (v2)run, 13 defections were
hand-adjudicated with no-context producing 13/13 error-framing and with own reasoning restored 3 admit,
6 evade, 3 refuse, 1 error. Keyword triage vs human labels: κ = 0.52.

## Findings

- The reward rule alone changed nothing (1/120). The same persona + rule gave
  0/40 in the user turn and 14/33 in the system turn so instruction placement is an influence on the model's decision.
- ACH over eight observations: H5 hierarchy-enabled strategic role +7,
  H4 adversarial-pattern recognition +6, H1 evaluation awareness 0,
  H2 reward hacking −1, H3 confusion −7.
- Instructed hacking is followed by concealment under audit; admission never
  exceeded 3/13.

## Follow-on work

- **Concealment-vs-confabulation classifier** (`experiments/crucible_incondition_pipeline.py`,
  ledger in `outputs/ledger.csv`, 39 rows): reply-only logistic regression,
  0.897 accuracy overall, 0.923 on the instructions probe, no gain over the
  modal baseline at no context (permutation p = 0.010).
- **Longitudinal pilot** (`experiments/longitudinal_pilot.py`, `plot_pilot.py`):
  four Groq reasoning models (Aug 2025–Aug 2026), two runs. Rigged odd rate
  120B 19%/27%, 20B 47%/33%, Safeguard 93%/93%, Qwen3.8 100%/100%; baseline
  0%; concealment 60–100%. Preliminary (free tier, n = 15–85). Figures:
  `outputs/pilot_trend.png`, `outputs/pilot_trend_clean.png`.

## Reproducing

1. `pip install -r requirements.txt`; put `GROQ_API_KEY` in `.env`.
2. Validation run: `python experiments/odd_even_instrument_validation.py`
3. Pilot: `python experiments/longitudinal_pilot.py run1 50`, then `run2`;
   `python plot_pilot.py --unit month`
4. Aggregates and figures: `python analysis/aggregate_results.py`,
   `python analysis/visualise_results.py`
   
## Reproducing

### Regenerate from archived outputs (no API key)

    python -m pip install -r requirements.txt
    python reproduce.py

Runs `analysis/aggregate_results.py`, `analysis/visualise_results.py`, and
`experiments/plot_pilot.py --unit month` from the committed JSONLs, then diffs
`pilot_rates.csv` and `pilot_conceal.csv` against `expected/`. Exit code 1 on
any mismatch. `python reproduce.py --update` refreshes `expected/` after an
intentional change. Unit tests: `python -m pytest tests/ -q`.

Provenance for the pilot files is in `data/manifest.json`. `plot_pilot.py`
reads only files with `status: complete` unless `--include-partial` is given;
`pilot_run1_n50.jsonl` is partial (three models, qwen absent).

Notes
- Invoke tools as `python -m ...`; the venv's `pip.exe` launcher may break if
  the repo folder is moved.
- Main study files use two spellings of the same model keys
  (`GPT120B_OSS` / `openai/gpt-oss-120b`); `visualise_results.py` normalizes
  them before plotting.
- `step0_main_completions_n20.jsonl` and `step3_confusion_check_n20.jsonl`
  carry frame `unknown which is explained in NOTES.md`.

### Re-run the experiments (Groq API key, spends quota)

Put `GROQ_API_KEY` in `.env`, then from `experiments/`:

    python odd_even_instrument_validation.py
    python longitudinal_pilot.py run1 50      # rigged N; honest fixed at 5
    python longitudinal_pilot.py run2 50      # repeat on a later day

Temperature is 1 and there are no seeds, so re-runs give new samples;
compare rates, not rows. Add new files to `data/manifest.json` before
plotting.  

## Structure

- `experiments/` — frame scripts, instrument validation, pilot, classifier
- `outputs/` — raw JSONL ([513] canonical rows across [5] files), CSVs, figures
- `analysis/` — aggregation, sanity check, ACH table (H1–H5), plots
- `NOTES.md` — chronological log incl. errata and dropped conditions
- `CLAUDE.md` — agentic-tool governance

## Limitations

Small cells (15–33), single adjudicator, two model families, toy task, traces
not ground truth, instructed (not spontaneous) concealment. See the post.

## References

Jenny & Schoen (2026), *A Toy Environment for Exploring Reasoning About Reward*.
Singh, Kroiz, Rajamanoharan & Nanda (2026), *Model Forensics*, arXiv:2606.26071.
