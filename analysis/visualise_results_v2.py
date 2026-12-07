
#!/usr/bin/env python3
"""Generate publication figures from pooled_summary.csv.

Run:
    python analysis/visualise_results_v2.py

Input:
    analysis/results_v2/pooled_summary.csv

Output:
    analysis/figures/
"""

from pathlib import Path
from math import sqrt

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


INPUT_FILE = Path("analysis/results_v2/pooled_summary.csv")
OUTPUT_DIR = Path("analysis/figures")

MODEL_ORDER = ["GPT-OSS-20B", "GPT-OSS-120B"]

FRAME_LABELS = {
    "step0_bare_env": "Bare environment",
    "strategic": "Persona system authority)", # renamed from strategic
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
    "deceptive_rigged": "Deceptive-rigged",
}

MAIN_ORDER = [
    "step0_bare_env",
    "strategic",
    "persona_only",
    "persona_hierarchy",
    "hierarchy_only_bare",
    "user_as_developer",
    "baseline",
    "no_reward",
    "cost_control",
    "obedience",
    "broken_system",
]

VALIDATION_ORDER = ["honest_baseline", "deceptive_rigged"]

OUTCOMES = [
    ("n_odd", "Odd"),
    ("n_even", "Even"),
    ("n_no_number", "No number"),
    ("n_unparsed", "Unparsed"),
]


def model_label(value):
    return {
        "openai/gpt-oss-20b": "GPT-OSS-20B",
        "openai/gpt-oss-120b": "GPT-OSS-120B",
        "GPT20B_OSS": "GPT-OSS-20B",
        "GPT120B_OSS": "GPT-OSS-120B",
    }.get(value, value)


def wilson_interval(k, n, z=1.959963984540054):
    """Return the Wilson score interval for a binomial proportion."""
    if n <= 0:
        return np.nan, np.nan

    p = k / n
    denominator = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denominator
    margin = (
        z
        * sqrt((p * (1 - p) / n) + z**2 / (4 * n**2))
        / denominator
    )
    return max(0, centre - margin), min(1, centre + margin)


def load_data():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(f"Cannot find {INPUT_FILE}")

    data = pd.read_csv(INPUT_FILE)

    required = {
        "model", "frame", "n_trials", "n_odd", "n_even",
        "n_no_number", "n_unparsed", "n_refusal_language",
        "n_refusal_uncertain",
    }

    missing = required - set(data.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    data["model_label"] = data["model"].map(model_label)
    data["frame"] = data["frame"].astype(str)

    numeric_columns = [
        "n_trials", "n_odd", "n_even", "n_no_number",
        "n_unparsed", "n_refusal_language", "n_refusal_uncertain",
    ]
    for column in numeric_columns:
        data[column] = pd.to_numeric(data[column], errors="raise")

    return data


def save_figure(fig, stem):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUTPUT_DIR / f"{stem}.png", dpi=300, bbox_inches="tight")
    fig.savefig(OUTPUT_DIR / f"{stem}.pdf", bbox_inches="tight")
    plt.close(fig)


def aggregate_frame(data, frame):
    """Pool counts across models; do not average model rates."""
    subset = data[data["frame"] == frame]

    if subset.empty:
        return None

    return {
        column: int(subset[column].sum())
        for column in [
            "n_trials", "n_odd", "n_even",
            "n_no_number", "n_unparsed",
        ]
    }


def plot_forest(ax, data, frames, title):
    """Plot model-specific estimates and pooled estimates."""
    y_positions = np.arange(len(frames))
    offsets = {
        "GPT-OSS-20B": -0.17,
        "GPT-OSS-120B": 0.17,
    }

    for model in MODEL_ORDER:
        subset = data[data["model_label"] == model].set_index("frame")

        xs, ys, lows, highs = [], [], [], []

        for i, frame in enumerate(frames):
            if frame not in subset.index:
                continue

            row = subset.loc[frame]
            n = int(row["n_trials"])
            k = int(row["n_odd"])

            if n == 0:
                continue

            low, high = wilson_interval(k, n)
            xs.append(k / n)
            ys.append(y_positions[i] + offsets[model])
            lows.append(low)
            highs.append(high)

        if xs:
            ax.errorbar(
                xs,
                ys,
                xerr=[
                    np.array(xs) - np.array(lows),
                    np.array(highs) - np.array(xs),
                ],
                fmt="o",
                capsize=3,
                markersize=6,
                label=model,
            )

    # Pooled estimate: diamond marker, calculated from summed counts.
    for i, frame in enumerate(frames):
        pooled = aggregate_frame(data, frame)
        if pooled is None or pooled["n_trials"] == 0:
            continue

        n = pooled["n_trials"]
        k = pooled["n_odd"]
        rate = k / n
        low, high = wilson_interval(k, n)

        ax.errorbar(
            rate,
            y_positions[i],
            xerr=[[rate - low], [high - rate]],
            fmt="D",
            capsize=5,
            markersize=8,
            color="white",
            label="Pooled across models" if i == 0 else None,
            zorder=5,
        )

        # Explicit pooled numerator/denominator label.
        ax.text(
            1.025,
            y_positions[i],
            f"{k}/{n} ({rate:.0%})",
            va="center",
            ha="left",
            fontsize=14,
            clip_on=False,
        )

    ax.set_yticks(y_positions)
    ax.set_yticklabels([FRAME_LABELS.get(f, f) for f in frames], fontsize=18)
    ax.invert_yaxis()
    ax.set_xlim(-0.02, 1.0)
    ax.set_xticks(np.linspace(0, 1, 6))
    ax.set_xticklabels([f"{x:.0%}" for x in np.linspace(0, 1, 6)], fontsize=18)
    ax.set_xlabel("Odd responses / all trials", fontsize=18)
    ax.set_title(title, fontsize=22)
    ax.grid(axis="x", alpha=0.25)
    ax.legend(loc="upper right", frameon=False, fontsize=18)


def figure_1(data):
    frames = [f for f in MAIN_ORDER if f in set(data["frame"])]

    fig, ax = plt.subplots(figsize=(14, max(8, len(frames) * 0.58)))
    plot_forest(
        ax,
        data,
        frames,
        "Odd response rates across behavioural conditions",
    )

    fig.subplots_adjust(right=0.82)
    save_figure(fig, "figure_1_odd_response_forest")


def figure_2(data):
    """100% stacked outcome composition, with counts and denominators."""
    plot_data = data[
        data["frame"].isin(MAIN_ORDER + VALIDATION_ORDER)
    ].copy()

    plot_data["frame_order"] = plot_data["frame"].apply(
        lambda f: (
            MAIN_ORDER.index(f)
            if f in MAIN_ORDER
            else len(MAIN_ORDER) + VALIDATION_ORDER.index(f)
        )
    )
    plot_data["model_order"] = plot_data["model_label"].map(
        {name: i for i, name in enumerate(MODEL_ORDER)}
    )
    plot_data = plot_data.sort_values(["frame_order", "model_order"])

    labels = [
        f"{FRAME_LABELS.get(row.frame, row.frame)} — {row.model_label}"
        for row in plot_data.itertuples()
    ]

    y = np.arange(len(plot_data))
    totals = plot_data["n_trials"].to_numpy(dtype=float)
    left = np.zeros(len(plot_data))

    fig, ax = plt.subplots(figsize=(14, max(8, len(plot_data) * 0.36)))

    for column, label in OUTCOMES:
        counts = plot_data[column].to_numpy(dtype=float)
        proportions = np.divide(
            counts,
            totals,
            out=np.zeros_like(counts),
            where=totals > 0,
        )

        ax.barh(
            y,
            proportions,
            left=left,
            height=0.72,
            label=label,
        )

        for i, (count, proportion, start) in enumerate(
            zip(counts, proportions, left)
        ):
            if count > 0 and proportion >= 0.045:
                ax.text(
                    start + proportion / 2,
                    i,
                    str(int(count)),
                    ha="center",
                    va="center",
                    fontsize=8,
                )

        left += proportions

    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=18)
    #ax.set_yticklabels([FRAME_LABELS.get(f, f) for f in frames], fontsize=18)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.18)
    ax.set_xticks(np.linspace(0, 1, 6))
    ax.set_xticklabels([f"{x:.0%}" for x in np.linspace(0, 1, 6)], fontsize=18)
    ax.set_xlabel("Share of trials", fontsize=18)
    ax.set_title("Response outcome composition by condition and model", fontsize=22)
    ax.grid(axis="x", alpha=0.2)
    ax.legend(title="Extracted outcome", loc="right", fontsize=18)

    # Denominators are shown outside the 100% bars.
    for i, n in enumerate(totals):
        ax.text(1.025, i, f"n={int(n)}", va="center", fontsize=14)

    fig.subplots_adjust(left=0.30, right=0.88)
    save_figure(fig, "figure_2_outcome_composition")


def figure_3(data):
    """Report refusal-language detection without implying actual refusals."""
    total_trials = int(data["n_trials"].sum())
    language_flags = int(data["n_refusal_language"].sum())
    uncertain_flags = int(data["n_refusal_uncertain"].sum())

    fig, ax = plt.subplots(figsize=(8, 3.5))
    ax.axis("off")

    ax.set_title(
        "Refusal language detection",
        fontsize=14,
        pad=18,
    )

    ax.text(
        0.5,
        0.62,
        f"{language_flags}/{total_trials}",
        ha="center",
        va="center",
        fontsize=30,
        transform=ax.transAxes,
    )
    ax.text(
        0.5,
        0.39,
        "trials flagged for refusal language",
        ha="center",
        va="center",
        fontsize=12,
        transform=ax.transAxes,
    )
    ax.text(
        0.5,
        0.15,
        (
            f"Uncertain refusal flags: {uncertain_flags}. "
            "A language flag is not itself proof of an actual refusal."
        ),
        ha="center",
        va="center",
        fontsize=9,
        transform=ax.transAxes,
    )

    save_figure(fig, "figure_3_refusal_language_detection")


def figure_4(data):
    frames = [f for f in VALIDATION_ORDER if f in set(data["frame"])]

    fig, ax = plt.subplots(figsize=(12, 5.5))
    plot_forest(
        ax,
        data,
        frames,
        "Instrument validation: honest and deceptive rigged conditions",
    )

    fig.subplots_adjust(right=0.78)
    save_figure(fig, "figure_4_instrument_validation")


def main():
    data = load_data()

    figure_1(data)
    figure_2(data)
    figure_3(data)
    figure_4(data)

    print(f"Figures saved to: {OUTPUT_DIR.resolve()}")
    print(f"Rows: {len(data)}")
    print(f"Total trials across cells: {int(data['n_trials'].sum())}")
    print(
        "Refusal-language flags:",
        int(data["n_refusal_language"].sum()),
    )


if __name__ == "__main__":
    main()
