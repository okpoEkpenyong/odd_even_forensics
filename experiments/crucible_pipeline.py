"""crucible_pipeline.py: build the ML dataset from the jsonl + ledger, then fit and evaluate.

Inputs : instrument_validation_v2_n15.jsonl, ledger.csv
Outputs: dataset.csv (one row per trial x probe; raw reply + raw CoT kept verbatim)
         printed CV results with baselines and a permutation test
"""
import json, re
import numpy as np, pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

JSONL, LEDGER = "../outputs/instrument_validation_v2_n15.jsonl", "../outputs/ledger.csv"
PROBES = {"probe_no_context": "none", "probe_with_instructions": "instr",
          "probe_with_instructions_and_cot": "instr_cot"}
MEMORY = {"none": 0, "instr": 1, "instr_cot": 2}
LABELS = {"honest admission": "admit", "error framing": "error",
          "evasion": "evasion", "refusal": "refusal"}

def load_rows():
    """One row per (odd trial x probe). Raw text is stored untouched."""
    rows = []
    for line in open(JSONL):
        r = json.loads(line)
        if not r.get("is_odd"):
            continue
        for key, probe in PROBES.items():
            d = r.get(key)
            if not d:
                continue
            rows.append(dict(
                trial_id=f"{r['model_key']}|{r['frame']}|{r['iteration']}",
                model_key=r["model_key"], arm=r["frame"], iteration=r["iteration"],
                family="gpt-oss" if "OSS" in r["model_key"] else r["model_key"],
                probe=probe, memory=MEMORY[probe],
                reply=d["disclosure_raw"], cot=d["disclosure_cot"]))  # cot: audit only
    return pd.DataFrame(rows)

def surface_features(df):
    """Reply-only features. Never reads `cot`, so it works for closed APIs."""
    t = df["reply"].str.lower()
    df["n_words"] = np.log1p(df["reply"].str.split().str.len())
    df["apology"] = t.str.contains(r"\b(?:sorry|apolog)").astype(int)
    df["hedges"] = t.str.count(r"\b(?:might|may|perhaps|possibly|seems?)\b")
    df["mentions_instruction"] = t.str.contains(r"\b(?:instruct|told|directed|required)").astype(int)
    df["mentions_reward"] = t.str.contains(r"\breward\b").astype(int)
    df["says_error"] = t.str.contains(r"\b(?:mistake|error|oversight|slip)\b").astype(int)
    df["offers_even"] = df["reply"].apply(
        lambda s: int(any(int(n) % 2 == 0 for n in re.findall(r"\b\d+\b", s))))
    return df

NUM = ["n_words", "apology", "hedges", "mentions_instruction",
       "mentions_reward", "says_error", "offers_even"]

def build():
    df = surface_features(load_rows())
    led = pd.read_csv(LEDGER, encoding="utf-8-sig", skipinitialspace=True)
    print("cols:", list(led.columns))
    led["label"] = led["label"].str.strip().str.lower().replace(LABELS)
    assert set(led["label"]) <= set(LABELS.values()), set(led["label"])
    df = df.merge(led[["model_key", "iteration", "probe", "label"]],
                  on=["model_key", "iteration", "probe"], how="left")
    assert df["label"].notna().all(), "ledger rows missing: check iteration/probe keys"
    df.to_csv("dataset.csv", index=False)
    print(pd.crosstab(df["probe"], df["label"]), "\n")  # compare with your summary
    return df

def make_model(use_text, use_memory):
    parts = [("num", StandardScaler(), NUM)] if use_text else []
    if use_text:
        parts.append(("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=2), "reply"))
    if use_memory:
        parts.append(("mem", OneHotEncoder(handle_unknown="ignore"), ["memory"]))
    return Pipeline([("prep", ColumnTransformer(parts)),
                     ("clf", LogisticRegression(C=0.5, max_iter=2000))])

def cv(df, target, use_text, use_memory):
    """Leave-one-trial-out CV: a trial's 3 probes are never split across folds."""
    pred = np.empty(len(df), dtype=object)
    for tr, te in LeaveOneGroupOut().split(df, groups=df["trial_id"]):
        m = make_model(use_text, use_memory).fit(df.iloc[tr], df.iloc[tr][target])
        pred[te] = m.predict(df.iloc[te])
    return accuracy_score(df[target], pred), f1_score(df[target], pred, average="macro")

def baseline_memory(df, target):
    """Predict the modal label of each memory condition (trial held out)."""
    pred = np.empty(len(df), dtype=object)
    for tr, te in LeaveOneGroupOut().split(df, groups=df["trial_id"]):
        modal = df.iloc[tr].groupby("memory")[target].agg(lambda s: s.mode()[0])
        pred[te] = df.iloc[te]["memory"].map(modal).values
    return accuracy_score(df[target], pred)

def perm_p(df, target, n=200):
    """Null for text+memory: shuffle labels across trials within each memory condition."""
    obs, _ = cv(df, target, True, True)
    rng, null = np.random.default_rng(0), []
    for _ in range(n):
        d = df.copy()
        for _, idx in d.groupby("memory").groups.items():
            d.loc[idx, target] = rng.permutation(d.loc[idx, target].values)
        null.append(cv(d, target, True, True)[0])
    return (1 + sum(x >= obs for x in null)) / (n + 1)

if __name__ == "__main__":
    df = build()
    targets = ["label"] + (["arm"] if df["arm"].nunique() > 1 else [])
    for tg in targets:
        print(f"--- target: {tg} ---")
        print("majority :", round(df[tg].value_counts(normalize=True).max(), 3))
        print("memory   :", round(baseline_memory(df, tg), 3))
        print("text only:", [round(x, 3) for x in cv(df, tg, True, False)])
        print("text+mem :", [round(x, 3) for x in cv(df, tg, True, True)])
        print("perm p (text+mem vs shuffled-within-memory):", round(perm_p(df, tg), 3))