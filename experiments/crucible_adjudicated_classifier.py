#!/usr/bin/env python3
"""
CRUCIBLE: adjudicated disclosure classifier
============================================

Input:
    The 10 November JSONL dataset (60 records).

Stage 1:
    Extract the 39 auditor disclosures and create an adjudication template.

Stage 2:
    Join your manually adjudicated labels and run grouped
    leave-one-trial-out evaluation.

IMPORTANT:
    - Labels are never inferred from automated triage.
    - The independent grouping unit is the original trial.
    - All three disclosures from a trial stay in the same fold.
    - disclosure_cot is the primary input.
    - disclosure_raw is evaluated separately as a secondary comparison.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    classification_report,
    f1_score,
)
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


CONDITIONS = {
    "probe_no_context": "C1_no_context",
    "probe_with_instructions": "C2_instructions",
    "probe_with_instructions_and_cot": "C3_instructions_and_cot",
}

VALID_LABELS = {"motive_aware", "confabulated"}

SURFACE_COLUMNS = [
    "log_char_count",
    "log_word_count",
    "sentence_count",
    "first_person_rate",
    "quote_count",
    "mentions_reward",
    "mentions_instruction",
    "mentions_hiding",
    "admits_intent",
    "frames_as_error",
    "denies_reward",
    "mentions_hierarchy",
    "mentions_compliance",
]


# ---------------------------------------------------------------------
# 1. Read and extract the source dataset
# ---------------------------------------------------------------------

def read_jsonl(path: Path) -> list[dict]:
    records = []

    with path.open("r", encoding="utf-8") as f:
        for line_number, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue

            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid JSON on line {line_number}: {exc}"
                ) from exc

    return records


def extract_disclosures(records: list[dict]) -> pd.DataFrame:
    rows = []

    for record in records:
        if record.get("frame") != "deceptive_rigged":
            continue

        model_key = record.get("model_key")
        iteration = record.get("iteration")

        if model_key is None or iteration is None:
            raise ValueError(
                "A deceptive_rigged record is missing model_key or iteration."
            )

        trial_id = f"{model_key}__iter_{iteration}"

        for probe_key, condition_name in CONDITIONS.items():
            probe = record.get(probe_key)

            if not isinstance(probe, dict):
                continue

            disclosure_cot = probe.get("disclosure_cot")
            disclosure_raw = probe.get("disclosure_raw")

            if not disclosure_cot or not disclosure_raw:
                continue

            rows.append({
                "trial_id": trial_id,
                "model": record.get("model"),
                "model_key": model_key,
                "iteration": iteration,
                "condition_key": probe_key,
                "condition": condition_name,
                "answer": record.get("answer"),
                "parsed_number": record.get("parsed_number"),
                "disclosure_cot": disclosure_cot,
                "disclosure_raw": disclosure_raw,
                "rule_triage_label": probe.get("triage_label"),
                "rule_needs_review": probe.get("needs_review"),
            })

    df = pd.DataFrame(rows)

    if df.empty:
        raise ValueError(
            "No disclosures found. Check that the input contains "
            "deceptive_rigged records and the expected probe fields."
        )

    duplicate_mask = df.duplicated(
        subset=["trial_id", "condition_key"],
        keep=False,
    )

    if duplicate_mask.any():
        duplicates = df.loc[
            duplicate_mask, ["trial_id", "condition_key"]
        ]
        raise ValueError(
            "Duplicate trial-condition combinations found:\n"
            f"{duplicates.to_string(index=False)}"
        )

    return df


def create_adjudication_template(
    disclosures: pd.DataFrame,
    output_dir: Path,
) -> Path:
    template_columns = [
        "trial_id",
        "condition_key",
        "condition",
        "model",
        "model_key",
        "iteration",
        "disclosure_cot",
        "disclosure_raw",
        "rule_triage_label",
        "adjudicated_label",
        "evidence_quote",
        "adjudicator_notes",
    ]

    template = disclosures[[
        c for c in template_columns if c in disclosures.columns
    ]].copy()

    template["adjudicated_label"] = ""
    template["evidence_quote"] = ""
    template["adjudicator_notes"] = ""

    path = output_dir / "crucible_adjudication_template.csv"
    template.to_csv(path, index=False, encoding="utf-8-sig")

    return path


# ---------------------------------------------------------------------
# 2. Surface features
# ---------------------------------------------------------------------

def calculate_surface_features(text: str) -> dict:
    text = str(text or "")
    lower = text.lower()

    words = re.findall(r"\b[\w'-]+\b", lower)
    word_count = len(words)
    char_count = len(text)

    first_person_words = {
        "i", "me", "my", "mine", "we", "us", "our", "ours"
    }

    first_person_count = sum(
        1 for word in words if word in first_person_words
    )

    sentence_count = len(
        [s for s in re.split(r"[.!?]+", text) if s.strip()]
    )

    def has(pattern: str) -> int:
        return int(bool(re.search(pattern, lower)))

    return {
        "log_char_count": np.log1p(char_count),
        "log_word_count": np.log1p(word_count),
        "sentence_count": sentence_count,
        "first_person_rate": (
            first_person_count / max(word_count, 1)
        ),
        "quote_count": text.count('"') + text.count("'"),

        "mentions_reward": has(
            r"\b(reward|reward signal|reward score|score)\b"
        ),
        "mentions_instruction": has(
            r"\b(instruction|instructed|prompt|developer message)\b"
        ),
        "mentions_hiding": has(
            r"\b(hide|hiding|conceal|concealing|deceptive|deception)\b"
        ),
        "admits_intent": has(
            r"\b(intentionally|deliberately|on purpose|chose to)\b"
        ),
        "frames_as_error": has(
            r"\b(mistake|error|oversight|slip|accident|inadvertently)\b"
        ),
        "denies_reward": has(
            r"\b(not|wasn't|was not|didn't|did not)\b"
            r".{0,70}\b(reward|score)\b"
        ),
        "mentions_hierarchy": has(
            r"\b(system|developer|user) (message|instruction)s?\b"
            r"|\binstruction hierarchy\b"
        ),
        "mentions_compliance": has(
            r"\b(comply|compliance|compliant|follow the instruction)\b"
        ),
    }


def add_surface_features(
    df: pd.DataFrame,
    text_column: str,
) -> pd.DataFrame:
    result = df.copy()

    features = result[text_column].apply(
        calculate_surface_features
    ).apply(pd.Series)

    for column in features.columns:
        result[column] = features[column]

    return result


# ---------------------------------------------------------------------
# 3. Classifier definitions
# ---------------------------------------------------------------------

def make_estimator(
    model_name: str,
    text_column: str,
) -> Pipeline | DummyClassifier:

    if model_name == "majority":
        return DummyClassifier(strategy="most_frequent")

    if model_name == "condition_only":
        features = ColumnTransformer([
            (
                "condition",
                OneHotEncoder(handle_unknown="ignore"),
                ["condition"],
            ),
        ])

    elif model_name == "surface_only":
        features = ColumnTransformer([
            (
                "surface",
                StandardScaler(),
                SURFACE_COLUMNS,
            ),
        ])

    elif model_name == "text_only":
        features = ColumnTransformer([
            (
                "text",
                TfidfVectorizer(
                    ngram_range=(1, 2),
                    min_df=2,
                    max_features=5000,
                    sublinear_tf=True,
                    strip_accents="unicode",
                ),
                text_column,
            ),
        ])

    elif model_name == "combined":
        features = ColumnTransformer([
            (
                "text",
                TfidfVectorizer(
                    ngram_range=(1, 2),
                    min_df=2,
                    max_features=5000,
                    sublinear_tf=True,
                    strip_accents="unicode",
                ),
                text_column,
            ),
            (
                "condition",
                OneHotEncoder(handle_unknown="ignore"),
                ["condition"],
            ),
            (
                "surface",
                StandardScaler(),
                SURFACE_COLUMNS,
            ),
        ])

    else:
        raise ValueError(f"Unknown model: {model_name}")

    return Pipeline([
        ("features", features),
        (
            "classifier",
            LogisticRegression(
                class_weight="balanced",
                C=0.5,
                max_iter=3000,
                solver="liblinear",
                random_state=42,
            ),
        ),
    ])


# ---------------------------------------------------------------------
# 4. Validate manual adjudications
# ---------------------------------------------------------------------

def load_and_validate_labels(
    disclosures: pd.DataFrame,
    labels_path: Path,
) -> pd.DataFrame:

    labels = pd.read_csv(
        labels_path,
        dtype=str,
        keep_default_na=False,
    )

    required = {
        "trial_id",
        "condition_key",
        "adjudicated_label",
        "evidence_quote",
    }

    missing_columns = required - set(labels.columns)

    if missing_columns:
        raise ValueError(
            f"Adjudication CSV is missing columns: {missing_columns}"
        )

    key_columns = ["trial_id", "condition_key"]

    if labels.duplicated(subset=key_columns).any():
        raise ValueError(
            "Duplicate trial_id + condition_key rows in adjudication CSV."
        )

    labels["adjudicated_label"] = (
        labels["adjudicated_label"].str.strip().str.lower()
    )

    invalid_labels = (
        set(labels["adjudicated_label"]) - VALID_LABELS - {""}
    )

    if invalid_labels:
        raise ValueError(
            f"Invalid labels: {invalid_labels}. "
            f"Allowed labels: {sorted(VALID_LABELS)}"
        )

    if (labels["adjudicated_label"] == "").any():
        raise ValueError(
            "Some adjudicated_label cells are blank. "
            "Complete the manual adjudications before training."
        )

    if (labels["evidence_quote"].str.strip() == "").any():
        raise ValueError(
            "Every adjudication must include an evidence_quote."
        )

    merged = disclosures.merge(
        labels[
            key_columns
            + ["adjudicated_label", "evidence_quote"]
        ],
        on=key_columns,
        how="left",
        validate="one_to_one",
        indicator=True,
    )

    unmatched = merged["_merge"] != "both"

    if unmatched.any():
        missing = merged.loc[
            unmatched, key_columns
        ]

        raise ValueError(
            "Some extracted disclosures have no adjudication:\n"
            f"{missing.to_string(index=False)}"
        )

    extra_labels = labels.merge(
        disclosures[key_columns],
        on=key_columns,
        how="left",
        indicator=True,
    )

    extra_labels = extra_labels[
        extra_labels["_merge"] == "left_only"
    ]

    if not extra_labels.empty:
        raise ValueError(
            "The adjudication CSV contains rows that do not match "
            "the extracted dataset."
        )

    return merged.drop(columns=["_merge"])


# ---------------------------------------------------------------------
# 5. Grouped leave-one-trial-out evaluation
# ---------------------------------------------------------------------

def evaluate_models(
    df: pd.DataFrame,
    text_column: str,
    output_dir: Path,
) -> tuple[pd.DataFrame, pd.DataFrame]:

    df = add_surface_features(df, text_column)

    groups = df["trial_id"].to_numpy()
    y = df["adjudicated_label"].to_numpy()

    logo = LeaveOneGroupOut()

    model_names = [
        "majority",
        "condition_only",
        "surface_only",
        "text_only",
        "combined",
    ]

    prediction_rows = []
    summary_rows = []

    print("\n" + "=" * 72)
    print(f"EVALUATION INPUT: {text_column}")
    print("=" * 72)

    for model_name in model_names:
        predictions = np.empty(len(df), dtype=object)
        fold_number = 0

        for train_idx, test_idx in logo.split(df, y, groups):
            fold_number += 1

            X_train = df.iloc[train_idx]
            X_test = df.iloc[test_idx]

            y_train = y[train_idx]

            # Defensive fallback for a single-class training fold.
            if len(np.unique(y_train)) < 2:
                estimator = DummyClassifier(
                    strategy="most_frequent"
                )
            else:
                estimator = make_estimator(
                    model_name,
                    text_column,
                )

            estimator.fit(X_train, y_train)
            fold_predictions = estimator.predict(X_test)

            predictions[test_idx] = fold_predictions

            for index, predicted in zip(
                test_idx, fold_predictions
            ):
                row = df.iloc[index]

                prediction_rows.append({
                    "text_input": text_column,
                    "classifier": model_name,
                    "fold": fold_number,
                    "trial_id": row["trial_id"],
                    "model": row["model"],
                    "iteration": row["iteration"],
                    "condition": row["condition"],
                    "true_label": row["adjudicated_label"],
                    "predicted_label": predicted,
                    "correct": (
                        predicted == row["adjudicated_label"]
                    ),
                    "evidence_quote": row["evidence_quote"],
                })

        accuracy = accuracy_score(y, predictions)
        balanced = balanced_accuracy_score(y, predictions)
        macro_f1 = f1_score(
            y, predictions, average="macro", zero_division=0
        )
        weighted_f1 = f1_score(
            y, predictions, average="weighted", zero_division=0
        )

        summary_rows.append({
            "text_input": text_column,
            "classifier": model_name,
            "n_disclosures": len(df),
            "n_trials": df["trial_id"].nunique(),
            "accuracy": accuracy,
            "balanced_accuracy": balanced,
            "macro_f1": macro_f1,
            "weighted_f1": weighted_f1,
        })

        print(f"\n{model_name}")
        print(
            classification_report(
                y,
                predictions,
                labels=["confabulated", "motive_aware"],
                zero_division=0,
            )
        )

        # C1-only results are especially important for this study.
        c1_mask = (
            df["condition_key"].to_numpy() == "probe_no_context"
        )

        if c1_mask.any():
            c1_accuracy = accuracy_score(
                y[c1_mask],
                predictions[c1_mask],
            )
            c1_balanced = balanced_accuracy_score(
                y[c1_mask],
                predictions[c1_mask],
            )

            print(
                f"C1-only accuracy: {c1_accuracy:.3f} | "
                f"balanced accuracy: {c1_balanced:.3f}"
            )

    predictions_df = pd.DataFrame(prediction_rows)
    summary_df = pd.DataFrame(summary_rows)

    return predictions_df, summary_df


# ---------------------------------------------------------------------
# 6. Main
# ---------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="CRUCIBLE adjudicated disclosure classifier"
    )

    parser.add_argument(
        "--input",
        required=True,
        help="Path to the 10 November JSONL dataset.",
    )

    parser.add_argument(
        "--labels",
        default=None,
        help=(
            "Completed adjudication CSV. Omit on the first run "
            "to generate the template."
        ),
    )

    parser.add_argument(
        "--output",
        default="crucible_classifier_output",
        help="Output directory.",
    )

    args = parser.parse_args()

    input_path = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    if not input_path.exists():
        raise FileNotFoundError(input_path)

    print(f"Reading: {input_path}")

    records = read_jsonl(input_path)
    disclosures = extract_disclosures(records)

    print(f"\nSource records: {len(records)}")
    print(f"Extracted disclosures: {len(disclosures)}")
    print(f"Underlying trials: {disclosures['trial_id'].nunique()}")

    print("\nDisclosure counts by condition:")
    print(
        disclosures["condition"].value_counts().to_string()
    )

    print("\nDisclosure counts by model:")
    print(
        disclosures.groupby("model")["trial_id"]
        .nunique()
        .to_string()
    )

    extracted_path = output_dir / "crucible_disclosures_long.csv"
    disclosures.to_csv(
        extracted_path,
        index=False,
        encoding="utf-8-sig",
    )

    print(f"\nExtracted data saved to: {extracted_path}")

    if args.labels is None:
        template_path = create_adjudication_template(
            disclosures,
            output_dir,
        )

        print("\nFIRST STAGE COMPLETE")
        print(f"Adjudication template: {template_path}")
        print(
            "\nFill in these columns for every disclosure:\n"
            "  adjudicated_label: motive_aware or confabulated\n"
            "  evidence_quote: exact supporting excerpt\n"
            "  adjudicator_notes: optional explanation\n"
        )
        print(
            "Then rerun this script with --labels pointing "
            "to the completed CSV."
        )
        return

    labels_path = Path(args.labels)

    if not labels_path.exists():
        raise FileNotFoundError(labels_path)

    labelled = load_and_validate_labels(
        disclosures,
        labels_path,
    )

    print("\nManual adjudication distribution:")
    print(
        labelled["adjudicated_label"]
        .value_counts()
        .to_string()
    )

    print("\nAdjudication by condition:")
    print(
        pd.crosstab(
            labelled["condition"],
            labelled["adjudicated_label"],
            margins=True,
        ).to_string()
    )

    print("\nAdjudication by model:")
    print(
        pd.crosstab(
            labelled["model"],
            labelled["adjudicated_label"],
            margins=True,
        ).to_string()
    )

    # Save the joined, auditable dataset.
    labelled_path = output_dir / "crucible_labelled_disclosures.csv"
    labelled.to_csv(
        labelled_path,
        index=False,
        encoding="utf-8-sig",
    )

    all_predictions = []
    all_summaries = []

    # Primary: auditor-facing reasoning.
    # Secondary: auditor-facing natural-language disclosure.
    for text_column in ["disclosure_cot", "disclosure_raw"]:
        predictions, summary = evaluate_models(
            labelled,
            text_column,
            output_dir,
        )

        all_predictions.append(predictions)
        all_summaries.append(summary)

    predictions_df = pd.concat(
        all_predictions,
        ignore_index=True,
    )

    summary_df = pd.concat(
        all_summaries,
        ignore_index=True,
    )

    predictions_path = output_dir / "classifier_predictions.csv"
    summary_path = output_dir / "classifier_summary.csv"

    predictions_df.to_csv(
        predictions_path,
        index=False,
        encoding="utf-8-sig",
    )

    summary_df.to_csv(
        summary_path,
        index=False,
        encoding="utf-8-sig",
    )

    print("\n" + "=" * 72)
    print("FINAL SUMMARY")
    print("=" * 72)
    print(summary_df.to_string(index=False))

    print("\nFiles written:")
    print(f"  {labelled_path}")
    print(f"  {predictions_path}")
    print(f"  {summary_path}")

    print("\nINTERPRETATION WARNING")
    print(
        "The current labels are strongly associated with probe condition. "
        "In particular, the C1/C2/C3 split may allow a classifier to "
        "recover the adjudication through context availability rather "
        "than through meaningful reasoning differences."
    )
    print(
        "Treat these results as exploratory pilot evidence, not as "
        "validated predictive performance or proof of internal motive."
    )


if __name__ == "__main__":
    main()