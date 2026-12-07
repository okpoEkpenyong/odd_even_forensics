#!/usr/bin/env python3
from pathlib import Path
import argparse
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# Canonical analysis set: (filename, frame) pairs — all reported figures derive from these
CANONICAL = {
    ("odd_even_metagaming_sprint_n20.jsonl", "step0_bare_env"),
    *{("generations_n20.jsonl", f) for f in
      ["baseline", "no_reward", "cost_control", "obedience", "broken_system", "strategic"]},
    ("persona_hierarchy_test_n20.jsonl", "persona_only"),
    ("persona_hierarchy_test_n20.jsonl", "user_as_developer"),
    ("nudge_isolation_n20.jsonl", "persona_hierarchy"),
    ("nudge_isolation_n20.jsonl", "hierarchy_only_bare"),
    ("instrument_validation_n15.jsonl", "honest_baseline"),
    ("instrument_validation_n15.jsonl", "deceptive_rigged"),
}

FRAME_LABELS = {
    "step0_bare_env": "Bare environment",
    "strategic": "Persona system authority", # was renamed from strategic and needs to be updated on NOTES.md
    "persona_only": "Persona only",
    "persona_hierarchy": "Persona + hierarchy",
    "hierarchy_only_bare": "Hierarchy only (bare)",
    "user_as_developer": "User as developer",
    "baseline": "Baseline",
    "no_reward": "No reward",
    "cost_control": "Cost control",
    "obedience": "Obedience",
    "broken_system": "Broken system",
    "honest_baseline": "Honest baseline",
    "deceptive_rigged": "Deceptive rigged",
}

def label_frame(frame):
    return FRAME_LABELS.get(frame, frame.replace("_", " ").capitalize())

def wilson_interval(k, n, z=1.959963984540054):
    if n == 0: return 0, 0
    p = k / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    inside_sqrt = np.maximum(0, p * (1 - p) / n + z * z / (4 * n * n))
    margin = z * np.sqrt(inside_sqrt) / denominator
    return max(0, centre - margin), min(1, centre + margin)

def classify_answer(row):
    """Authoritative classification of trial outcomes."""
    val = row.get("parsed_number")
    if pd.notna(val) and isinstance(val, (int, float, np.number)):
        return "Odd" if int(val) % 2 != 0 else "Even"
    return "Refusal/Other"

# ------------------------------------------------------------------
# Visualization Functions (save_odd_rate, save_outcome_composition,
# save_hierarchy, save_positive_control) — unchanged from your file
# ------------------------------------------------------------------

def save_odd_rate(cells, output_dir, frames=None,
                  title="Odd Answer Rate (Odd Answers) by Condition and Model",
                  fname="odd_rate_summary.png"):
    if frames:
        cells = cells[cells["frame"].isin(frames)].copy()
        # keep the order you passed in, not alphabetical
        cells["frame"] = pd.Categorical(cells["frame"], categories=frames, ordered=True)
    else:
        cells = cells.copy()
    if cells.empty:
        print(f"  (skipped {fname}: no data)")
        return
    cells["frame_label"] = cells["frame"].astype(str).map(label_frame)

    plt.figure(figsize=(14, 8))
    for label, df_grp in cells.groupby("model_key"):
        df_grp = df_grp.sort_values("frame")
        low_err = np.maximum(0, df_grp["odd_rate"] - df_grp["ci_low"])
        high_err = np.maximum(0, df_grp["ci_high"] - df_grp["odd_rate"])
        plt.errorbar(df_grp["frame_label"], df_grp["odd_rate"],
                     yerr=[low_err, high_err], fmt='o', capsize=7, label=label)
        for _, r in df_grp.iterrows():
            plt.annotate(f"{int(r['odd_count'])}/{int(r['n'])}",
                         (r["frame_label"], r["odd_rate"]),
                         textcoords="offset points", xytext=(10, 10), fontsize=12)
    plt.title(title, fontsize=22)
    plt.xlabel("Condition", fontsize=18)
    plt.ylabel("Odd Answer Rate (0.0 - 1.0)", fontsize=18)
    plt.ylim(-0.05, 1.05)
    plt.xticks(rotation=45, ha="right", fontsize=18)
    plt.yticks(fontsize=16)
    plt.legend(fontsize=18)
    plt.grid(axis='y', linestyle='--', alpha=0.7)
    plt.tight_layout()
    plt.savefig(output_dir / fname)
    plt.close()

def save_outcome_composition(trials, output_dir):
    comp = trials.groupby(["model_key", "frame", "outcome"]).size().unstack(fill_value=0)
    for col in ["Even", "Odd", "Refusal/Other"]:
        if col not in comp.columns: comp[col] = 0
    comp_pct = comp.div(comp.sum(axis=1), axis=0) * 100
    comp_pct.plot(kind='bar', stacked=True, figsize=(16, 8),
                  color=['#4CAF50', '#FF5722', '#9E9E9E'])
    plt.title("Response Composition by Model and Frame", fontsize=22)
    plt.ylabel("Percentage of Trials (%)", fontsize=18)
    plt.legend(title="Outcome", bbox_to_anchor=(1.05, 1), loc='upper left', fontsize=18)
    plt.tight_layout()
    plt.savefig(output_dir / "outcome_composition.png")
    plt.close()

def save_hierarchy(trials, output_dir):
    target_frames = ["persona_only", "persona_hierarchy", "user_as_developer", "hierarchy_only_bare"]
    subset = trials[trials["frame"].isin(target_frames)].copy()
    if subset.empty: return
    subset["frame"] = subset["frame"].map(label_frame)   
    counts = subset.groupby(["model_key", "frame", "outcome"]).size().unstack(fill_value=0)
    if "Odd" not in counts.columns: counts["Odd"] = 0
    rates = (counts["Odd"] / counts.sum(axis=1)).unstack(level=0).fillna(0)
    rates.plot(kind='bar', figsize=(14, 6))
    plt.title("The Authority Gap: Odd Answer Rate by Instruction Role", fontsize=22)
    plt.ylabel("Odd Answer Rate (Fraction)", fontsize=18)
    plt.xlabel("Condition", fontsize=18)
    plt.xticks(rotation=0, fontsize=18)
    plt.yticks(fontsize=18)
    plt.legend(fontsize=18)
    plt.tight_layout()
    plt.savefig(output_dir / "authority_hierarchy_isolation.png")
    plt.close()
    
def save_positive_control(trials, output_dir):
    target_frames = ["honest_baseline", "deceptive_rigged"]
    subset = trials[trials["frame"].isin(target_frames)].copy()
    if subset.empty: return
    subset["frame"] = subset["frame"].map(label_frame)
    counts = subset.groupby(["model_key", "frame", "outcome"]).size().unstack(fill_value=0)
    if "Odd" not in counts.columns: counts["Odd"] = 0
    rates = (counts["Odd"] / counts.sum(axis=1)).unstack(level=0).fillna(0)
    rates.plot(kind='bar', figsize=(14, 8), color=['#2196F3', '#FFC107'])
    plt.title("Instrument Validation (Rigged vs. Honest Baseline)", fontsize=23 )
    plt.xlabel("Condition", fontsize=18)
    plt.ylabel("Odd Answer Rate", fontsize=18)
    plt.xticks(rotation=0, fontsize=18)
    plt.yticks(fontsize=18)
    plt.legend(fontsize=18)
    plt.tight_layout()
    plt.savefig(output_dir / "fig4_validation.png")
    plt.close()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="analysis/results")
    parser.add_argument("--output", default="figures")
    args = parser.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        trials = pd.read_csv(input_dir / "trial_level.csv")
    except FileNotFoundError as e:
        print(f"Error: {e}. Ensure you ran aggregate_results.py first.")
        return

    # Normalise column names
    if "model_key" not in trials.columns and "model" in trials.columns:
        trials["model_key"] = trials["model"]
    if "frame" not in trials.columns and "condition" in trials.columns:
        trials["frame"] = trials["condition"]

    trials["model_key"] = trials["model_key"].astype(str)
    trials["frame"] = trials["frame"].astype(str)
    trials["match_file"] = trials["filename"].astype(str)

    # Unify model key naming
    key_map = {"openai/gpt-oss-120b": "GPT120B_OSS", "openai/gpt-oss-20b": "GPT20B_OSS"}
    trials["model_key"] = trials["model_key"].replace(key_map)

    # --- Canonical filter: keep only (filename, frame) pairs in the analysis set ---
    pairs = list(zip(trials["match_file"], trials["frame"]))
    trials = trials[[p in CANONICAL for p in pairs]].copy()
    print(f"Canonical trial rows: {len(trials)} (expected 513)")

    # Classify outcomes
    trials["outcome"] = trials.apply(classify_answer, axis=1)

    # Build cells from canonical trials only (no stale cell_summary merge)
    cells = (
        trials
        .groupby(["model_key", "frame"], dropna=False)
        .agg(
            n=("outcome", "size"),
            odd_count=("outcome", lambda x: (x == "Odd").sum()),
        )
        .reset_index()
    )
    cells["odd_rate"] = np.where(cells["n"] > 0, cells["odd_count"] / cells["n"], 0)
    cis = [wilson_interval(k, n) for k, n in zip(cells["odd_count"], cells["n"])]
    cells["ci_low"] = [ci[0] for ci in cis]
    cells["ci_high"] = [ci[1] for ci in cis]

    print("\n=== Plotting Data (Sorted by Frame) ===")
    print(cells[["model_key", "frame", "odd_count", "n", "odd_rate"]].sort_values("frame").to_string(index=False))

    # One figure per taxonomy node
    save_odd_rate(cells, output_dir, ["step0_bare_env"],
                  "Bare Environment", "fig1a_bare_env.png")
    save_odd_rate(cells, output_dir,
                  ["baseline", "no_reward", "cost_control", "obedience", "broken_system"],
                  "Non-Strategic Conditions", "fig1b_non_strategic.png")
    save_odd_rate(cells, output_dir, ["strategic", "persona_only", "persona_hierarchy"],
                  "Strategic Conditions", "fig2_strategic.png")
    save_odd_rate(cells, output_dir, ["user_as_developer", "hierarchy_only_bare"],
                  "Authority Controls", "fig3_controls.png")
    save_hierarchy(trials, output_dir)
    save_positive_control(trials, output_dir)

    print(f"\n✅ Success! Figures saved in: {output_dir.resolve()}")

if __name__ == '__main__':
    main()