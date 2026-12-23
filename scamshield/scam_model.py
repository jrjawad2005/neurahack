"""Cleaning, features, multi-task models, output rules, calibration and the competition metric."""
import re
import unicodedata
from multiprocessing import Pool  # used only for bulk cleaning

import numpy as np
from scipy.sparse import hstack, csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.metrics import f1_score

TECHS = ["T1", "T2", "T3", "T4", "T5", "T6"]
FRAUD = (1, 2, 3, 4)

# ---------------------------------------------------------------------------------------------------------------------
# cleaning
# ---------------------------------------------------------------------------------------------------------------------
CYR = str.maketrans("аеорсхуіјѕԁһКМНТВАЕОРСХ", "aeopcxyijsdhKMHTBAEOPCX")
BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
LEET = [(re.compile(r"(?<=[a-z])0(?=[a-z])"), "o"), (re.compile(r"(?<=[a-z])1(?=[a-z])"), "i"),
        (re.compile(r"(?<=[a-z])3(?=[a-z])"), "e"), (re.compile(r"(?<=[a-z])@(?=[a-z])"), "a"),
        (re.compile(r"(?<=[a-z])\$(?=[a-z])"), "s"), (re.compile(r"\bp1n\b"), "pin")]
URL = re.compile(r"(?:h[tx]{2}ps?://|www\[?\.\]?)\S+|\b[\w-]+\[\.\][\w\[\].\-/?=&]+")
SUS_TLD = re.compile(r"\.(top|xyz|site|link|online|click|info|live|shop|icu|buzz|cfd|rest|apk|tk|ml|ga)\b")
OFFICIAL = re.compile(r"\.(com\.bd|gov\.bd|org\.bd|edu\.bd)\b|//(www\.)?[a-z]+\.com\b(?!-)")
PHONE = re.compile(r"(?<![\w])(?:\+?880\s?)?0?1[\dx]{8,10}\b|\b09\d{3}-?[\dx]{4,}\b", re.I)
DIAL = re.compile(r"\*\d{2,3}(?:\*\d+)*#")
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
MONEY = re.compile(r"(?:\btk\.?|\btaka\b|\bbdt\b|টাকা|৳|\$)\s*\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s*(?:k\b|tk\b|taka\b|bdt\b|টাকা|/-|lakh|lac)")
REPEAT = re.compile(r"([^\W\d_])\1{2,}")
MARKER = re.compile(r"(?:^|\|\|\|)\s*(?:\[[^\]]{1,25}\][^:|]{0,20}|[A-Za-z][A-Za-z ]{0,10}):", re.M)


BRANDS = {
    "mfsbrand": "bkash|bikash|nagad|rocket|upay|mcash|surecash|sure cash|tap|ok wallet|pathao pay|cellfin|বিকাশ|নগদ|রকেট|উপায়",
    "bankbrand": "dutch bangla bank|dutch-bangla bank|dbbl|brac bank|city bank|ebl|ucb|prime bank|islami bank|sonali bank|standard chartered|"
                 "mutual trust bank|mtb|pubali bank|jamuna bank|bank asia|southeast bank|ab bank|janata bank|agrani bank|dhaka bank|one bank",
    "telcobrand": "grameenphone|gp|robi|banglalink|airtel|teletalk|skitto|গ্রামীণফোন|রবি|বাংলালিংক",
    "courierbrand": "pathao courier|sundarban courier|sa paribahan|redx|steadfast|paperfly|ecourier|dhl|fedex|janani courier|karatoa courier|"
                    "karatoa|sheba delivery|delivery tiger|ups|aramex|সুন্দরবন কুরিয়ার",
    "shopbrand": "daraz|chaldal|foodpanda|shwapno|aarong|bata|pickaboo|star tech|yellow|apex|walton|rokomari|othoba|agora|meena bazar|"
                 "sailor|le reve|ryans|shajgoj|evaly|pathao food|pathao|uber|amazon|alibaba",
    "utilbrand": "desco|dpdc|nesco|breb|palli bidyut|wasa|titas gas|titas|btcl|karnaphuli gas",
}
BRAND_RE = [(re.compile(r"(?<![\w\u0980-\u09ff])(?:" + v + r")(?![\w\u0980-\u09ff])"), f" {k} ") for k, v in BRANDS.items()]


def clean(text):
    t = unicodedata.normalize("NFKC", str(text))
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Cf")      # zero-width and other format chars
    t = t.translate(CYR).translate(BN_DIGITS).lower()
    for pat, rep in LEET:
        t = pat.sub(rep, t)
    t = t.replace("hxxp", "http").replace("[.]", ".")

    def url_token(m):
        u = m.group(0)
        kind = "urltg" if "t.me" in u else "urlshort" if ("bit.ly" in u or "tinyurl" in u) else \
            "urlsus" if SUS_TLD.search(u) or u.endswith(".apk") else "urlok" if OFFICIAL.search(u) else "urlother"
        words = " ".join(w for w in re.split(r"[^a-z]+", u.split("//")[-1]) if 3 <= len(w) <= 12 and w not in ("www", "com", "http", "https"))
        return f" {kind} {words} "

    t = re.sub(r"h(?:ttps?)://\S+|www\.\S+|\b[\w-]+\.(?:top|xyz|site|link|online|click|info|live|shop|icu|buzz|cfd|rest|com|bd|me|ly)\b\S*", url_token, t)
    t = DIAL.sub(" dialcode ", t)
    t = PHONE.sub(" phonenum ", t)
    t = MONEY.sub(" num taka ", t)
    t = NUM.sub(lambda m: " num " if len(m.group(0).replace(",", "")) < 4 or "," in m.group(0) else " numcode ", t)
    t = REPEAT.sub(r"\1", t)
    t = MARKER.sub(" ||| spk ", t)
    t = re.sub(r"\|\|\|", " turn ", t)
    t = re.sub(r"[^\wঀ-৿ ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# Bangla script -> Latin (Avro-style, lossy) so Bangla and Banglish share features
_CONS = {0x995: "k", 0x996: "kh", 0x997: "g", 0x998: "gh", 0x999: "ng", 0x99A: "ch", 0x99B: "ch", 0x99C: "j", 0x99D: "jh", 0x99E: "n",
         0x99F: "t", 0x9A0: "th", 0x9A1: "d", 0x9A2: "dh", 0x9A3: "n", 0x9A4: "t", 0x9A5: "th", 0x9A6: "d", 0x9A7: "dh", 0x9A8: "n",
         0x9AA: "p", 0x9AB: "f", 0x9AC: "b", 0x9AD: "bh", 0x9AE: "m", 0x9AF: "j", 0x9B0: "r", 0x9B2: "l", 0x9B6: "sh", 0x9B7: "sh",
         0x9B8: "s", 0x9B9: "h", 0x9DC: "r", 0x9DD: "rh", 0x9DF: "y", 0x9CE: "t", 0x982: "ng"}
_VOW = {0x985: "o", 0x986: "a", 0x987: "i", 0x988: "i", 0x989: "u", 0x98A: "u", 0x98B: "ri", 0x98F: "e", 0x990: "oi", 0x993: "o", 0x994: "ou"}
_SIGN = {0x9BE: "a", 0x9BF: "i", 0x9C0: "i", 0x9C1: "u", 0x9C2: "u", 0x9C3: "ri", 0x9C7: "e", 0x9C8: "oi", 0x9CB: "o", 0x9CC: "ou"}
BN_CONS = {chr(k): v for k, v in _CONS.items()}
BN_VOW = {chr(k): v for k, v in _VOW.items()}
BN_SIGN = {chr(k): v for k, v in _SIGN.items()}
NUKTA = {"\u09af\u09bc": "\u09df", "\u09a1\u09bc": "\u09dc", "\u09a2\u09bc": "\u09dd"}
HASANTA, CHANDRA = "\u09cd", "\u0981"


def romanize(text):
    for a, b in NUKTA.items():
        text = text.replace(a, b)
    out, chars = [], list(text)
    for i, ch in enumerate(chars):
        nxt = chars[i + 1] if i + 1 < len(chars) else ""
        if ch in BN_CONS:
            out.append(BN_CONS[ch])
            if nxt not in BN_SIGN and nxt != HASANTA and "\u0980" <= nxt <= "\u09ff" and ch not in ("\u0982", "\u09ce"):
                out.append("o")
        elif ch in BN_SIGN:
            out.append(BN_SIGN[ch])
        elif ch in BN_VOW:
            out.append(BN_VOW[ch])
        elif ch in (HASANTA, CHANDRA, "\u09bc"):
            continue
        else:
            out.append(ch)
    return "".join(out)


PHON = [(re.compile(p), r) for p, r in [(r"bh", "v"), (r"ph", "f"), (r"([kgcjtdsr])h", r"\1"), (r"z", "j"), (r"w(?=[aeiou])", "o"),
                                        (r"ee|ea", "i"), (r"oo|ou", "u"), (r"y(?![aeiou])", "i"), (r"([a-z])\1+", r"\1"),
                                        (r"ck", "k"), (r"q", "k"), (r"x", "ks"), (r"c(?=[eiy])", "s"), (r"c", "k")]]


def phonetic(text):
    t = romanize(text)
    for rx, rep in PHON:
        t = rx.sub(rep, t)
    return t


BANGLISH = re.compile(r"\b(apnar|apni|korun|ami|amar|taka|hobe|theke|ache|ase|kintu|ekhon|ekhoni|bhai|vai|kore|korte|na|ki|keno|jonno|din|dao|pathan|bolen)\b")


def clean_all(texts, workers=None):
    texts = list(texts)
    if len(texts) < 20_000:
        return [clean(t) for t in texts]
    with Pool(workers) as pool:
        return pool.map(clean, texts, chunksize=5_000)


# ---------------------------------------------------------------------------------------------------------------------
# features and models
# ---------------------------------------------------------------------------------------------------------------------
CRED = r"(?:\botp\b|\bpin\b|password|passcode|\bcvv\b|\bnid\b|card number|verification code|\bcode\b|ওটিপি|পিন|পাসওয়ার্ড|কোড)"
ASK = r"(?:\bsend\b|\bshare\b|\btell\b|\breply\b|\bgive\b|\benter\b|\bbolen\b|\bbolo\b|\bdin\b(?! e\b)|\bdao\b|\bpathan\b|\bpathao\b|\bprovide\b|read out|\btype\b|\bconfirm\b|(?<![\u0980-\u09ff])দিন|বলুন|পাঠান|বলেন)"
INTENT = {
    "cred_ask": re.compile(f"{ASK}.{{0,35}}{CRED}|{CRED}.{{0,25}}{ASK}"),
    "cred_neg": re.compile(r"(?:do not|don't|dont|never|not)\b.{0,20}(?:share|disclose|tell|give)|kauke.{0,12}(?:bolben|diben|dibe|bolbe|dio)|"
                           r"(?:bolben|diben|dibi|dibe) na|only with the rider|দেবেন না|বলবেন না|কাউকে|never ask|will never call|kokhono chay na"),
    "money_back": re.compile(r"ferot|send it back|return (?:it|the money|my money)|accidentally sent|vul kore|bhul kore|wrong number|bhul number|vul e|ভুল করে|ফেরত"),
    "emergency": re.compile(r"bipode|emergency|hospital|lost my phone|phone hariye|notun number|new number|taratari|বিপদ|জরুরি"),
    "warning": re.compile(r"\bscam|\bfake\b|fraud|protarona|প্রতারণা|sabdhan|সাবধান|beware|ignore kor|report|blocked the number|eirokom|এই ধরনের"),
    "pay_ask": re.compile(r"(?:\bpay\b|deposit|\bfee\b|charge|send tk|pathan|transfer|পরিশোধ|ফি).{0,30}(?:\btk\b|taka|টাকা|num)|(?:tk|taka) num.{0,20}(?:pay|din|pathan|fee)"),
    "prize": re.compile(r"\bwon\b|\bwin\b|jit|winner|lucky|prize|reward|gift|bonus|cashback|জিতে|পুরস্কার|ক্যাশব্যাক|উপহার"),
    "parcel": re.compile(r"parcel|package|courier|delivery|customs|shipment|পার্সেল|ডেলিভারি"),
    "earn": re.compile(r"income|earn|salary|beton|\bjob\b|\btask|invest|profit|crypto|commission|আয়|বেতন|বিনিয়োগ"),
    "receipt": re.compile(r"successful|received|credited|debited|balance|trxid|receipt|sofol|সফল|পেয়েছেন|ব্যালেন্স"),
    "contact_ask": re.compile(r"\bcall\b|whatsapp|\breply\b|inbox|contact|\bjoin\b|install|download|click|tap\b|visit|korun|যোগাযোগ|ক্লিক|যোগ দিন"),
    "bad_link": re.compile(r"urlsus|urlshort|urltg|urlother"),
    "quote": re.compile(r"[\"'“”‘’]"),
}


INTERACT = False


def _stats(texts, raw):
    """Dense intent and shape signals that carry across scenario families and languages."""
    rows = []
    for t, r in zip(texts, raw):
        words = t.split()
        n = max(len(words), 1)
        vowelless = sum(1 for w in words if len(w) >= 5 and w.isascii() and not re.search(r"[aeiou]", w))
        f = {name: bool(rx.search(r if name == "quote" else t)) for name, rx in INTENT.items()}
        cred_only = f["cred_ask"] and not f["cred_neg"]
        derived = [cred_only, f["prize"] and f["parcel"], f["prize"] and f["cred_ask"],
                   not (cred_only or f["pay_ask"] or f["bad_link"] or f["contact_ask"] or f["money_back"]),
                   f["warning"] and f["quote"], f["receipt"] and not (cred_only or f["pay_ask"] or f["bad_link"])]
        base = [float(v) for v in list(f.values()) + derived]
        flags = [2.0 * v for v in base]
        if INTERACT:
            flags += [base[i] * base[j] for i in range(len(base)) for j in range(i + 1, len(base))]
        bn = sum("\u0980" <= ch <= "\u09ff" for ch in r) / max(len(r), 1)
        bl = min(len(BANGLISH.findall(t)) / n * 4, 1.0)
        rows.append([min(r.count("|||"), 11) / 11, min(len(words), 120) / 120, vowelless / n, bn, float(len(words) <= 3),
                     bl, float(bn > 0.3), float(bn < 0.05 and bl > 0.2), float(bn < 0.05 and bl <= 0.2)] + flags)
    return csr_matrix(np.array(rows, dtype=np.float32))


class Features:
    def fit(self, texts):
        big = len(texts) > 50_000
        self.char = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=2,
                                    max_features=600_000 if big else 400_000, dtype=np.float32).fit(texts)
        self.word = TfidfVectorizer(ngram_range=(1, 2), token_pattern=r"\S+", sublinear_tf=True, min_df=2,
                                    max_features=200_000, dtype=np.float32).fit(texts)
        ph = [phonetic(t) for t in texts]
        self.phon = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=2,
                                    max_features=400_000, dtype=np.float32).fit(ph)
        vocab = self.word.vocabulary_
        self.known = {w for w in vocab if " " not in w}
        return self

    def transform(self, texts, raw):
        ph = [phonetic(t) for t in texts]
        return hstack([self.char.transform(texts), self.word.transform(texts), self.phon.transform(ph), _stats(texts, raw)], format="csr")

    def known_share(self, texts):
        out = []
        for t in texts:
            words = [w for w in t.split() if w not in ("turn", "spk")]
            out.append(sum(w in self.known for w in words) / len(words) if words else 0.0)
        return np.array(out)


def lr(C, **kw):
    return LogisticRegression(C=C, max_iter=2000, class_weight="balanced", **kw)


class ScamModel:
    """Task A (label), Task B (six binary technique models) and Task C (action, fraud rows only)."""

    def __init__(self, C_label=30.0, C_tech=4.0, C_action=6.0, use_svm=False):
        self.C = (C_label, C_tech, C_action)
        self.use_svm = use_svm

    def fit(self, texts, raw, label, techniques, action):
        self.feat = Features().fit(texts)
        X = self.feat.transform(texts, raw)
        label, action = np.asarray(label), np.asarray(action)
        self.label_model = lr(self.C[0]).fit(X, label)
        self.label_svm = LinearSVC(C=0.5, class_weight="balanced").fit(X, label) if self.use_svm else None
        tech = tech_matrix(techniques)
        self.tech_models = [lr(self.C[1]).fit(X, tech[:, j]) for j in range(6)]
        fraud = np.isin(label, FRAUD)
        self.action_model = lr(self.C[2]).fit(X[fraud], action[fraud])
        self.tech_thr = np.full(6, 0.5)
        return self

    def predict_proba(self, texts, raw, batch=50_000):
        out = {"label": [], "tech": [], "action": []}
        for i in range(0, len(texts), batch):
            X = self.feat.transform(texts[i:i + batch], raw[i:i + batch])
            pl = self.label_model.predict_proba(X)
            if self.label_svm is not None:
                d = self.label_svm.decision_function(X)
                e = np.exp(3 * (d - d.max(1, keepdims=True)))
                pl = 0.5 * pl + 0.5 * e / e.sum(1, keepdims=True)
            out["label"].append(pl)
            out["tech"].append(np.column_stack([m.predict_proba(X)[:, 1] for m in self.tech_models]))
            out["action"].append(self.action_model.predict_proba(X))
        res = {k: np.vstack(v) for k, v in out.items()}
        res["known"] = self.feat.known_share(texts)
        return res


def tech_matrix(techniques):
    return np.array([[t in str(s).split("|") for t in TECHS] for s in techniques], dtype=int)


# ---------------------------------------------------------------------------------------------------------------------
# turning probabilities into a consistent submission
# ---------------------------------------------------------------------------------------------------------------------
def decide(p_label, p_tech, p_action, action_classes, tech_thr, known=None):
    label = p_label.argmax(1)
    if known is not None:
        label = np.where(known == 0, 0, label)                     # noise-only text is labelled legitimate
    tech = p_tech >= tech_thr
    fraud = np.isin(label, FRAUD)
    act = np.asarray(action_classes)[p_action.argmax(1)]
    act = np.where(fraud, act, 0)
    # structural links from the labelling guide
    tech[label == 2, 3] = True                                      # prize scams bait with a reward
    tech[label == 3, 5] = True                                      # job/investment schemes
    tech[(label == 1) & (act == 1), 1] = True                       # credential harvesting
    tech[act == 2, 2] = True                                        # a payment request is advance-fee deception
    empty = fraud & ~tech.any(1)
    tech[empty, p_tech[empty].argmax(1)] = True
    tech[~fraud] = False
    techniques = np.array(["|".join(t for t, on in zip(TECHS, row) if on) or "NONE" for row in tech])
    return label, techniques, act


def tune_tech_thresholds(p_tech, y_tech, grid=np.linspace(0.2, 0.8, 25)):
    return np.array([grid[np.argmax([f1_score(y_tech[:, j], p_tech[:, j] >= g, zero_division=0) for g in grid])]
                     for j in range(6)])


class Calibrator:
    """Isotonic map from the top label probability to P(label is correct), shrunk toward the base rate."""

    def fit(self, p_max, correct, shrink=0.1):
        self.iso = IsotonicRegression(out_of_bounds="clip", y_min=0.02, y_max=0.995).fit(p_max, correct)
        self.base, self.shrink = float(np.mean(correct)), shrink
        return self

    def __call__(self, p_max):
        return np.clip((1 - self.shrink) * self.iso.predict(p_max) + self.shrink * self.base, 0.01, 0.995)


# ---------------------------------------------------------------------------------------------------------------------
# metric (public parts of the composite; hidden subsets approximated by the caller)
# ---------------------------------------------------------------------------------------------------------------------
def macro(y, p):
    labels = sorted(set(y) | set(p))
    return f1_score(y, p, labels=labels, average="macro", zero_division=0)


def tech_macro(y_tech_str, p_tech_str):
    Y, P = tech_matrix(y_tech_str), tech_matrix(p_tech_str)
    scores = [f1_score(Y[:, j], P[:, j], zero_division=0) for j in range(6) if Y[:, j].any() or P[:, j].any()]
    return float(np.mean(scores)) if scores else 1.0


def composite(y_label, y_tech, y_action, p_label, p_tech, p_action, conf, noisy=None, novel=None, shift=None):
    y_label, p_label = np.asarray(y_label), np.asarray(p_label)
    parts = {"A": macro(y_label, p_label), "B": tech_macro(y_tech, p_tech), "C": macro(np.asarray(y_action), np.asarray(p_action)),
             "Cal": 1 - float(np.mean((np.asarray(conf) - (y_label == p_label)) ** 2))}
    weights = {"A": .40, "B": .15, "C": .10, "Cal": .05}
    for key, mask, w in (("robust", noisy, .10), ("novel", novel, .10), ("shift", shift, .10)):
        if mask is not None and np.any(mask):
            parts[key], weights[key] = macro(y_label[mask], p_label[mask]), w
    parts["S"] = sum(parts[k] * w for k, w in weights.items()) / sum(weights.values())
    return parts


class StackedModel:
    """Level 1: ScamModel. Level 2: gradient-boosted trees on (level-1 label probabilities + dense intent signals),
    trained on out-of-fold predictions where whole scenario families were held out, so it learns how far to trust
    each signal on unseen stories."""

    def __init__(self, folds=3, **kw):
        self.folds, self.kw = folds, kw

    def fit(self, texts, raw, label, techniques, action, groups):
        from sklearn.ensemble import HistGradientBoostingClassifier
        from sklearn.model_selection import GroupKFold
        texts, raw, label = list(texts), list(raw), np.asarray(label)
        techniques, action = np.asarray(techniques), np.asarray(action)
        oof = np.zeros((len(texts), 6))
        for tr, va in GroupKFold(self.folds).split(texts, groups=groups):
            m = ScamModel(**self.kw).fit([texts[i] for i in tr], [raw[i] for i in tr], label[tr], techniques[tr], action[tr])
            oof[va] = m.predict_proba([texts[i] for i in va], [raw[i] for i in va])["label"]
        self.base = ScamModel(**self.kw).fit(texts, raw, label, techniques, action)
        self.action_model = self.base.action_model
        Z = np.hstack([oof, _stats(texts, raw).toarray()])
        self.stack = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31, l2_regularization=1.0,
                                                    random_state=0).fit(Z, label)
        return self

    def predict_proba(self, texts, raw):
        p = self.base.predict_proba(texts, raw)
        Z = np.hstack([p["label"], _stats(texts, raw).toarray()])
        p["label"] = 0.5 * self.stack.predict_proba(Z) + 0.5 * p["label"]
        return p