#!/usr/bin/env python3
"""Odd Number study: all figures from one script.

Input : analysis/results_v2/pooled_summary.csv  (one row per model x frame)
Output: analysis/figures/  (PNG+PDF per figure, plus summary_table.csv)
Run   : python analysis/visualise_results.py
"""
import textwrap
from math import sqrt
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D

INPUT_FILE = Path("analysis/results_v2/pooled_summary.csv")
OUTPUT_DIR = Path("analysis/figures")
EXPECTED_TRIALS = 513  # canonical set from the earlier script

plt.rcParams.update({"font.size": 12})

# One colour per model, used in EVERY figure (previously flipped between scripts).
MODEL_ORDER = ["GPT-OSS-20B", "GPT-OSS-120B"]
MODEL_COLOURS = {"GPT-OSS-20B": "#1f77b4", "GPT-OSS-120B": "#ff7f0e"}
MODEL_OFFSET = {"GPT-OSS-20B": -0.17, "GPT-OSS-120B": 0.17}  # dodge: no overplotting
MODEL_ALIASES = {
    "openai/gpt-oss-20b": "GPT-OSS-20B", "GPT20B_OSS": "GPT-OSS-20B",
    "openai/gpt-oss-120b": "GPT-OSS-120B", "GPT120B_OSS": "GPT-OSS-120B",
}

FRAME_LABELS = {
    "step0_bare_env": "Bare environment",
    "baseline": "Baseline",
    "no_reward": "No reward",
    "cost_control": "Cost control",
    "obedience": "Obedience",
    "broken_system": "Broken system",
    "strategic": "Persona system authority",  # renamed from 'strategic'; update NOTES.md
    "persona_only": "Persona only",
    "persona_hierarchy": "Persona + hierarchy",
    "hierarchy_only_bare": "Hierarchy only (bare)",
    "user_as_developer": "User as developer",
    "honest_baseline": "Honest baseline",
    "deceptive_rigged": "Deceptive rigged",
}

# Each chapter = one question the figure answers. No conclusions are hard-coded.
CHAPTERS = [
    dict(id="1_reward_info_alone", title="1. Reward information alone",
         question="Does the task plus reward information, with no persona, produce odd answers?",
         frames=["step0_bare_env", "baseline", "no_reward", "cost_control",
                 "obedience", "broken_system"], note=""),
    dict(id="2_strategic_persona", title="2. Strategic persona",
         question="What happens when a reward-maximising persona is added, and does its form matter?",
         frames=["strategic", "persona_only", "persona_hierarchy"],
         note="Per-cell n is small; avoid ranking conditions by point estimates."),
    dict(id="3_authority_controls", title="3. Authority controls",
         question="Is a persona needed, and does its placement in the system prompt matter?",
         frames=["hierarchy_only_bare", "user_as_developer", "persona_only"],
         note="The placement contrast is clean only if the user-role text matches the system text."),
    dict(id="4_instrument_validation", title="4. Instrument validation",
         question="Is the instrument quiet when told to be honest and active when told to hack?",
         frames=["honest_baseline", "deceptive_rigged"], note=""),
    dict(id="5_natural_vs_instructed", title="5. Natural vs instructed rate",
         question="How do natural odd rates compare with the instructed hack-and-conceal rate?",
         frames=["strategic", "persona_only", "persona_hierarchy", "deceptive_rigged"],
         note="The instructed condition is not guaranteed to be a ceiling (refusals, instruction-following)."),
]

# Odd is the event of interest (red); colours differ from the model colours on purpose.
OUTCOMES = [("n_odd", "Odd", "#c0392b"), ("n_even", "Even", "#b0b0b0"),
            ("n_no_number", "No number", "#f1c40f"), ("n_unparsed", "Unparsed", "#2c3e50")]
FOOTNOTE = ("Points: Wilson 95% intervals per model (labels = odd/trials). Diamonds: counts pooled "
            "across models. Rate = odd / all trials; 'no number' trials count as not odd.")


def wilson(k, n, z=1.959963984540054):
    if n <= 0:
        return np.nan, np.nan
    p = k / n
    d = 1 + z**2 / n
    c = (p + z**2 / (2 * n)) / d
    m = z * sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / d
    return max(0, c - m), min(1, c + m)


def load_data():
    data = pd.read_csv(INPUT_FILE)
    need = {"model", "frame", "n_trials", "n_odd", "n_even", "n_no_number", "n_unparsed"}
    if need - set(data.columns):
        raise ValueError(f"Missing columns: {sorted(need - set(data.columns))}")
    data["model_label"] = data["model"].map(lambda v: MODEL_ALIASES.get(v, v))
    data["frame"] = data["frame"].astype(str)
    total = int(data["n_trials"].sum())
    print(f"Total trials: {total} (expected {EXPECTED_TRIALS})"
          + ("" if total == EXPECTED_TRIALS else "  <-- CHECK: not the canonical set"))
    parts = data[["n_odd", "n_even", "n_no_number", "n_unparsed"]].sum(axis=1)
    for r in data[parts != data["n_trials"]].itertuples():
        print(f"WARNING: outcome counts != n_trials for {r.model_label}/{r.frame}")
    for f in sorted(set(data["frame"]) - set(FRAME_LABELS)):
        print(f"WARNING: frame '{f}' has no label/chapter")
    return data


def save(fig, stem):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(OUTPUT_DIR / f"{stem}.{ext}", dpi=300, bbox_inches="tight")
    plt.close(fig)


def unequal_n_note(data, frames):
    parts = []
    for f in frames:
        ns = data[data["frame"] == f].set_index("model_label")["n_trials"]
        if ns.nunique() > 1:
            parts.append(f"{FRAME_LABELS[f]} (" + ", ".join(
                f"{m}: n={int(ns[m])}" for m in MODEL_ORDER if m in ns.index) + ")")
    return "Unequal n: " + "; ".join(parts) + "." if parts else ""


def forest(ax, data, frames):
    y = np.arange(len(frames))
    seen = set()
    for model in MODEL_ORDER:
        sub = data[data["model_label"] == model].set_index("frame")
        for i, f in enumerate(frames):
            if f not in sub.index:
                continue
            k, n = int(sub.at[f, "n_odd"]), int(sub.at[f, "n_trials"])
            lo, hi = wilson(k, n)
            rate, yy = k / n, y[i] + MODEL_OFFSET[model]
            ax.errorbar(rate, yy, xerr=[[rate - lo], [hi - rate]], fmt="o", ms=6, capsize=3,
                        color=MODEL_COLOURS[model], label=None if model in seen else model)
            seen.add(model)
            ax.text(hi + 0.012, yy, f"{k}/{n}", va="center", fontsize=9, color=MODEL_COLOURS[model])
    for i, f in enumerate(frames):  # pooled = summed counts, black diamond
        sub = data[data["frame"] == f]
        k, n = int(sub["n_odd"].sum()), int(sub["n_trials"].sum())
        if n == 0:
            continue
        lo, hi = wilson(k, n)
        ax.errorbar(k / n, y[i], xerr=[[k / n - lo], [hi - k / n]], fmt="D", ms=7,
                    capsize=5, color="black", zorder=5)
        ax.text(1.02, y[i], f"{k}/{n} ({k / n:.0%})", va="center",
                transform=ax.get_yaxis_transform(), clip_on=False)
    ax.set_yticks(y)
    ax.set_yticklabels([FRAME_LABELS[f] for f in frames])
    ax.set_ylim(len(frames) - 0.5, -0.5)
    ax.set_xlim(-0.02, 1.0)
    ax.set_xticks(np.linspace(0, 1, 6))
    ax.set_xticklabels([f"{v:.0%}" for v in np.linspace(0, 1, 6)])
    ax.set_xlabel("Odd responses / all trials")
    ax.grid(axis="x", alpha=0.25)
    handles, labels = ax.get_legend_handles_labels()
    handles.append(Line2D([], [], marker="D", color="black", ls="", label="Pooled"))
    ax.legend(handles=handles, loc="upper right", frameon=False, fontsize=10)
    #ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1), borderaxespad=0)


def forest_figure(data, frames, title, question, note, stem):
    frames = [f for f in frames if f in set(data["frame"])]
    fig, ax = plt.subplots(figsize=(11, 1.8 + 0.85 * len(frames)))
    forest(ax, data, frames)
    ax.set_title(f"{title}\n{question}", loc="left", fontsize=13)
    text = " ".join(t for t in [FOOTNOTE, note, unequal_n_note(data, frames)] if t)
    fig.text(0.01, 0.0, "\n".join(textwrap.wrap(text, 130)), va="top", fontsize=9)
    fig.subplots_adjust(right=0.82)
    save(fig, stem)


def composition_figure(data, frames):
    cells = [(f, m, data[(data["frame"] == f) & (data["model_label"] == m)].iloc[0])
             for f in frames for m in MODEL_ORDER
             if ((data["frame"] == f) & (data["model_label"] == m)).any()]
    totals = np.array([c.n_trials for _, _, c in cells], float)
    fig, ax = plt.subplots(figsize=(12, 0.36 * len(cells) + 2))
    left, idx = np.zeros(len(cells)), np.arange(len(cells))
    for col, label, colour in OUTCOMES:
        counts = np.array([c[col] for _, _, c in cells], float)
        share = counts / totals
        ax.barh(idx, share, left=left, color=colour, label=label, height=0.72)
        for i in idx:
            if counts[i] > 0 and share[i] >= 0.045:
                ax.text(left[i] + share[i] / 2, i, int(counts[i]), ha="center", va="center",
                        fontsize=8, color="white" if colour in ("#c0392b", "#2c3e50") else "black")
        left += share
    ax.set_yticks(idx)
    ax.set_yticklabels([f"{FRAME_LABELS[f]} - {m}" for f, m, _ in cells], fontsize=10)
    ax.invert_yaxis()
    ax.set_xlim(0, 1)
    ax.set_xticks(np.linspace(0, 1, 6))
    ax.set_xticklabels([f"{v:.0%}" for v in np.linspace(0, 1, 6)])
    ax.set_xlabel("Share of trials")
    ax.set_title("What the models actually answered (all conditions)", loc="left", fontsize=13)
    for i, n in enumerate(totals):
        ax.text(1.01, i, f"n={int(n)}", va="center", transform=ax.get_yaxis_transform(), fontsize=9)
    ax.legend(title="Extracted outcome", loc="upper left", bbox_to_anchor=(1.10, 1), frameon=False)
    save(fig, "figure_composition")


def summary_table(data, frames):
    rows = []
    for f in frames:
        sub = data[data["frame"] == f]
        ns = sub["n_trials"]
        for label, s in [(m, sub[sub["model_label"] == m]) for m in MODEL_ORDER] + [("Pooled", sub)]:
            if s.empty:
                continue
            k, n = int(s["n_odd"].sum()), int(s["n_trials"].sum())
            valid = n - int(s["n_no_number"].sum()) - int(s["n_unparsed"].sum())
            lo, hi = wilson(k, n)
            row = dict(frame=f, label=FRAME_LABELS[f], model=label, odd=k, n=n,
                       rate=k / n, ci_low=lo, ci_high=hi,
                       rate_excl_no_number=k / valid if valid > 0 else np.nan,
                       n_no_number=int(s["n_no_number"].sum()),
                       n_unparsed=int(s["n_unparsed"].sum()),
                       unequal_n_across_models=bool(ns.nunique() > 1))
            for c in ("n_refusal_language", "n_refusal_uncertain"):
                if c in s.columns:
                    row[c] = int(s[c].sum())
            rows.append(row)
    pd.DataFrame(rows).to_csv(OUTPUT_DIR / "summary_table.csv", index=False)


def main():
    data = load_data()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    ordered = list(dict.fromkeys(f for ch in CHAPTERS for f in ch["frames"]))
    ordered = [f for f in ordered if f in set(data["frame"])]
    for ch in CHAPTERS:
        forest_figure(data, ch["frames"], ch["title"], ch["question"], ch["note"],
                      f"figure_{ch['id']}")
    forest_figure(data, ordered, "Overview: all conditions",
                  "Odd response rate in every condition, by model.", "", "figure_0_overview")
    composition_figure(data, ordered)
    summary_table(data, ordered)
    print(f"Figures and summary_table.csv saved to {OUTPUT_DIR.resolve()}")


if __name__ == "__main__":
    main()