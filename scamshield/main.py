"""ScamShield BD demo: paste a message, see what the Round 1 model makes of it. Messages are scored in memory, never stored."""
import json
import os

import joblib
import numpy as np
from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import scam_model as sm

HERE = os.path.dirname(os.path.abspath(__file__))
_saved = joblib.load(os.path.join(HERE, "model.joblib"))
MODEL, CAL = _saved["model"], _saved["cal"]
INFO = json.load(open(os.path.join(HERE, "model_info.json")))

LABELS = ["Legitimate", "Account or OTP scam", "Prize or lottery scam", "Fake job or investment", "Fake delivery or parcel", "Promotional spam"]
TECH = {"T1": "Pretends to be an organisation", "T2": "Asks for a PIN, OTP or personal details", "T3": "Asks for a payment",
        "T4": "Dangles a prize or reward", "T5": "Pressure, threats or emotional pull", "T6": "Fake earning or investment offer"}
ACTION = ["", "Share a code, PIN or personal details", "Send money or pay a fee", "Click a link",
          "Install an app, join a group or do a task", "Call or reply"]
TOKENS = {"phonenum": "a phone number", "urlsus": "a suspicious link", "urlshort": "a shortened link", "urltg": "a Telegram link",
          "urlother": "a link", "urlok": "an official-looking link", "dialcode": "a dial code", "mfsbrand": "a mobile wallet name"}
SKIP = {"turn", "spk", "num", "taka", "numcode"}
FILLER = set("the to of a an is are was be will your you our for and or in on at by it this that from with have has all only we my me "
             "ami amar apni apnar tumi tomar e er ta te ke o ar".split())

app = FastAPI(title="ScamShield BD demo", docs_url=None, redoc_url=None)


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def clues(clean_text, label):
    """The words that pushed the model hardest towards this label (from its word features only)."""
    feat, lr = MODEL.feat, MODEL.label_model
    x = feat.word.transform([clean_text]).tocoo()
    start = len(feat.char.vocabulary_)
    names = feat.word.get_feature_names_out()
    coef = lr.coef_[list(lr.classes_).index(label)]
    scored = sorted(((v * coef[start + j], names[j]) for j, v in zip(x.col, x.data)), reverse=True)
    out, used = [], set()
    for s, name in scored:
        words = name.split()
        if s <= 0 or all(w in SKIP or w in FILLER for w in words) or any(w in used for w in words) or (len(words) == 1 and len(name) < 3):
            continue
        used.update(words)
        shown = " ".join(TOKENS.get(w, w) for w in words if w not in SKIP)
        if shown and shown not in out:
            out.append(shown)
        if len(out) == 5:
            break
    return out


@app.get("/")
def index():
    return FileResponse(os.path.join(HERE, "static", "index.html"))


@app.get("/api/info")
def info():
    return INFO


@app.post("/api/check")
def check(msg: Message):
    c = sm.clean(msg.text)
    p = MODEL.predict_proba([c], [msg.text])
    lab, tech, act = sm.decide(p["label"], p["tech"], p["action"], MODEL.action_model.classes_, np.full(6, 0.5), p["known"])
    label = int(lab[0])
    unsure = float(p["known"][0]) < 0.35
    return {"label": label, "name": LABELS[label], "confidence": round(float(CAL(p["label"].max(1))[0]), 3), "unsure": unsure,
            "techniques": [TECH[t] for t in tech[0].split("|") if t in TECH], "action": ACTION[int(act[0])],
            "clues": clues(c, label), "scores": [{"name": n, "p": round(float(v), 4)} for n, v in zip(LABELS, p["label"][0])]}
