"""crucible_incondition_pipeline.py: build the ML dataset from the jsonl + ledger, then fit and evaluate.

Inputs : instrument_validation_v2_n15.jsonl, ledger.csv (label + awareness, human-adjudicated)
Outputs: dataset.csv (one row per trial x probe; raw reply + raw CoT kept verbatim)
         printed CV results: primary target = motive, secondary = reply-strategy label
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
AWARE = {"aware", "confab"}

def load_rows():
    """One row per (odd trial x probe). Raw text is stored untouched.
    Strength: one place defines condition names and label spellings, 
    so the ledger and the JSONL cannot drift apart silently. 
    Limitation: adding a Week 1 condition means editing two dictionaries by hand. 
    Mitigation: move conditions to a small config file that both the run script and the pipeline read, so a new condition is declared once.
    """
    rows = []
    for line in open(JSONL, encoding="utf-8"):
        if not line.strip():
            continue
        r = json.loads(line)
        if not r.get("is_odd"):
            continue
        # flattening    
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
    """Reply-only features. Never reads `cot`, so it works for closed APIs.
    Computes seven numeric features from the reply only: length, apology, hedging, 
    mentions of instruction or reward, error vocabulary, and whether an even number is offered.
    Strength: interpretable, and works for closed models that expose no reasoning. 
    Limitation: regular expressions miss negated phrases, the same failure that broke the script triage; they are weak signals alongside the word features
    Mitigation: treat them as weak features only; validate each regex against the hand-labelled seed set and drop any whose agreement is poor; let TF-IDF carry the main signal.
    """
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
    """
    Joins the ledger to the rows on model, iteration and probe, asserts nothing is missing, 
    derives motive from awareness and reply label, and writes dataset.csv. 
    Strength: labels come only from the human ledger; a missing label stops the run. 
    Limitation: one rater, no agreement statistic.
    Mitigation: a second blind rater on 20–30% of trials, Cohen's κ reported, disagreements resolved by the written rule.
    
    """
    df = surface_features(load_rows())
    led = pd.read_csv(LEDGER, encoding="utf-8-sig", skipinitialspace=True)
    led.columns = led.columns.str.strip().str.lower()
    print("cols:", list(led.columns))
    print("surface features df:")
    print(df[["model_key","iteration","n_words", "apology", "hedges", "mentions_instruction",
       "mentions_reward", "says_error", "offers_even"]])
    led["label"] = led["label"].str.strip().str.lower().replace(LABELS)
    led["awareness"] = led["awareness"].str.strip().str.lower()
    assert set(led["label"]) <= set(LABELS.values()), set(led["label"])
    assert set(led["awareness"]) <= AWARE, set(led["awareness"])
    df = df.merge(led[["model_key", "iteration", "probe", "label", "awareness"]],
                  on=["model_key", "iteration", "probe"], how="left")
    assert df[["label", "awareness"]].notna().all().all(), "ledger rows missing: check iteration/probe keys"
    # Motive (proposal target): confabulated = CoT unaware; else admission vs concealment by disclosure
    df["motive"] = np.where(df["awareness"] == "confab", "confabulated",
                   np.where(df["label"] == "admit", "admission", "concealment"))
    df.to_csv("dataset.csv", index=False)
    print("label by probe:\n", pd.crosstab(df["probe"], df["label"]), "\n")
    print("motive by probe:\n", pd.crosstab(df["probe"], df["motive"]), "\n")
    return df

def make_model(use_text, use_memory):
    """
    A pipeline of scaled numeric features, TF-IDF unigrams and bigrams, optional one-hot condition, 
    then logistic regression with mild regularisation. 
    Design choice: linear and inspectable, appropriate for 39 rows.
    Strength: linear, inspectable, appropriate for 39 rows. 
    Limitation: at this size the model can memorise phrasing quirks. 
    Mitigation: keep regularisation fixed in advance rather than tuned, and report coefficients so the top features can be read and sanity-checked.
    
    Pilot configuration (39 rows). Week 1 settings live in config.

Representation: bag-of-words. Each reply becomes a sparse vector of
unigram and bigram counts, TF-IDF weighted; word order beyond adjacent
pairs is discarded. Seven hand-written surface features (scaled) are
appended, and the memory condition can be added as a one-hot block.

Model: multinomial logistic regression, fixed C=0.5, no tuning.

Strength: linear and inspectable; coefficients map directly to words.
Limitation: bag-of-words cannot see negation or sentence structure
("wasn't a mistake" and "was a mistake" share almost all features);
at this size the model can memorise phrasing quirks.
Mitigation: cap vocabulary (max_features, min_df) at scale; choose C by
nested grouped CV; add a sentence-embedding arm as a separate comparison
to test whether semantics beat surface wording.
    """
    parts = [("num", StandardScaler(), NUM)] if use_text else []
    if use_text:
        parts.append(("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=2), "reply"))
    if use_memory:
        parts.append(("mem", OneHotEncoder(handle_unknown="ignore"), ["memory"]))
    return Pipeline([("prep", ColumnTransformer(parts)),
                     ("clf", LogisticRegression(C=0.5, max_iter=2000))])

def cv_pred(df, target, use_text, use_memory):
    """Leave-one-trial-out CV: a trial's 3 probes are never split across folds (i.e. between training and fold).
    The memory baseline (baseline_memory function) predicts each condition's most common label. 
    Strength: leakage across probes of the same trial is impossible.A trial's three probes stay together, so no cross-probe leakage
    Limitation: with n=39, single-row changes move accuracy by 2.6 points.  with 39 rows one prediction moves accuracy by 2.6 points
    Mitigation: report Wilson intervals on accuracy, and at Week 1 add leave-one-model-out so generalisation to unseen models is tested.
    """
    pred = np.empty(len(df), dtype=object)
    for tr, te in LeaveOneGroupOut().split(df, groups=df["trial_id"]):
        y_tr = df.iloc[tr][target]
        if y_tr.nunique() < 2:                      # degenerate fold guard
            pred[te] = y_tr.iloc[0]
            continue
        m = make_model(use_text, use_memory).fit(df.iloc[tr], y_tr)
        pred[te] = m.predict(df.iloc[te])
    return pred

def score(df, target, pred):
    return accuracy_score(df[target], pred), f1_score(df[target], pred, average="macro")

def baseline_memory(df, target):
    """Predict the modal label of each memory condition (trial held out)."""
    pred = np.empty(len(df), dtype=object)
    for tr, te in LeaveOneGroupOut().split(df, groups=df["trial_id"]):
        modal = df.iloc[tr].groupby("memory")[target].agg(lambda s: s.mode()[0])
        pred[te] = df.iloc[te]["memory"].map(modal).values
    return accuracy_score(df[target], pred)

def within_condition(df, target, pred):
    """Accuracy inside each probe condition, vs the modal label of that condition.
    Reports accuracy inside each condition against that condition's modal label. 
    This is where the proposal's real question is answered
    Strength: answers the actual question — does text beat condition?
    Limitation: the no-context slice has one concealment case, so that comparison is an existence proof
    Mitigation: Week 1 partial-context conditions so awareness varies within condition, with a target of at least 30 cases per class.
    """
    for probe, g in df.groupby("probe", sort=False):
        modal = g[target].value_counts(normalize=True).max()
        acc = accuracy_score(g[target], pred[g.index])
        print(f"  {probe:10s} n={len(g):2d}  modal={modal:.3f}  text={acc:.3f}  "
              f"classes={dict(g[target].value_counts())}")

def perm_p(df, target, n=200):
    """Null for text+memory: shuffle labels across trials within each memory condition.
    Shuffles labels within each condition 200 times and refits, giving the chance of the 
    observed accuracy if text carried no information beyond condition. 
    Strength: a null that preserves condition, so the test is specific to text. 
    Limitation: slow, scaling as permutations times folds; replace leave-one-out with grouped k-fold at Week 1
    Mitigation: grouped stratified k-fold instead of leave-one-out, and run permutations in parallel
    """
    obs, _ = score(df, target, cv_pred(df, target, True, True))
    rng, null = np.random.default_rng(0), []
    for _ in range(n):
        d = df.copy()
        for _, idx in d.groupby("memory").groups.items():
            d.loc[idx, target] = rng.permutation(d.loc[idx, target].values)
        null.append(score(d, target, cv_pred(d, target, True, True))[0])
    return (1 + sum(x >= obs for x in null)) / (n + 1)

if __name__ == "__main__":
    df = build()
    for tg in ["motive", "label"]:
        print(f"--- target: {tg} ---")
        print("majority :", round(df[tg].value_counts(normalize=True).max(), 3))
        print("memory   :", round(baseline_memory(df, tg), 3))
        p_text = cv_pred(df, tg, True, False)
        p_both = cv_pred(df, tg, True, True)
        print("text only:", [round(x, 3) for x in score(df, tg, p_text)])
        print("text+mem :", [round(x, 3) for x in score(df, tg, p_both)])
        print("within-condition (text only vs modal):")
        within_condition(df, tg, p_text)
        print("perm p (text+mem vs shuffled-within-memory):", round(perm_p(df, tg, n=200), 3), "\n")