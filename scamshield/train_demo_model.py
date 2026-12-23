"""Rebuilds model.joblib, the compact demo model: python train_demo_model.py  (about 3 minutes on a laptop, no API keys).

Same generator, cleaning, features and logistic-regression heads as the competition notebook, with fewer rows and features
so it fits on a small server. It does not use sample.csv, the Gemini examples, the transformer or the LLM stages.
"""
import json
import random

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import GroupShuffleSplit

import scam_model as sm
import train_generator as gen

SEED, ROWS, CHARS, WORDS, PHON = 42, 40_000, 60_000, 30_000, 60_000


def small_fit(self, texts):
    kw = dict(sublinear_tf=True, min_df=3, dtype=np.float32)
    self.char = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), max_features=CHARS, **kw).fit(texts)
    self.word = TfidfVectorizer(ngram_range=(1, 2), token_pattern=r"\S+", max_features=WORDS, **kw).fit(texts)
    self.phon = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), max_features=PHON, **kw).fit([sm.phonetic(t) for t in texts])
    self.known = {w for w in self.word.vocabulary_ if " " not in w}
    return self


def fit(d):
    return sm.ScamModel().fit(d.clean.tolist(), d.text.tolist(), d.label, d.techniques, d.action)


if __name__ == "__main__":
    sm.Features.fit = small_fit
    random.seed(SEED)
    np.random.seed(SEED)
    df = pd.DataFrame(gen.generate_v2(ROWS, seed=SEED))
    df["clean"] = [sm.clean(t) for t in df.text]
    df["fam"] = df.family.str.rsplit(":", n=1).str[0].where(df.family.str.count(":") == 2, df.family)
    tr, va = next(GroupShuffleSplit(1, test_size=0.2, random_state=SEED).split(df, groups=df.fam))
    val = df.iloc[va]
    m = fit(df.iloc[tr])
    p = m.predict_proba(val.clean.tolist(), val.text.tolist())
    lab, _, _ = sm.decide(p["label"], p["tech"], p["action"], m.action_model.classes_, np.full(6, 0.5), p["known"])
    acc = float((lab == val.label.values).mean())
    cal = sm.Calibrator().fit(p["label"].max(1), (lab == val.label.values).astype(float))
    joblib.dump({"model": fit(df), "cal": cal}, "model.joblib", compress=3)
    json.dump({"held_out_accuracy": round(acc, 4), "held_out_rows": len(val), "training_rows": ROWS}, open("model_info.json", "w"))
    print("held-out accuracy", acc, "on", len(val))
