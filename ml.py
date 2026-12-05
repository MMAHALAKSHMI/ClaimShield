"""ClaimShield ML: labelled synthetic claims -> Random Forest rejection model, plus the analytics dataset."""
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, roc_auc_score

CATS = ["room", "linked", "consumable", "medicine", "diagnostic", "implant", "admin"]
FEATURES = [f"is_{c}" for c in CATS] + ["excluded_by_policy", "room_over_cap", "waiting_active", "sublimit_over",
                                        "copay_pct", "item_share", "insurer_type", "vague_desc"]
NICE = {"excluded_by_policy": "Excluded by policy", "waiting_active": "In waiting period", "room_over_cap": "Room over cap",
        "is_consumable": "Is consumable", "sublimit_over": "Over sub-limit", "vague_desc": "Vague description",
        "is_linked": "Linked to room", "is_medicine": "Is medicine", "is_admin": "Is admin charge", "copay_pct": "Co-pay %",
        "is_diagnostic": "Is diagnostic", "is_room": "Is room rent", "is_implant": "Is implant", "item_share": "Share of bill",
        "insurer_type": "Insurer type"}


def make_training_data(n=30000, seed=42):
    rng = np.random.default_rng(seed)
    cat = rng.choice(len(CATS), n, p=[.14, .26, .12, .2, .14, .06, .08])
    onehot = np.eye(len(CATS))[cat]
    has_cap = rng.random(n) < .6
    over = np.where(has_cap & (rng.random(n) < .45), rng.uniform(0.05, 1.5, n), 0.0)
    excluded = np.where(cat == 2, rng.random(n) < .8, np.where(cat == 6, rng.random(n) < .6, rng.random(n) < .03)).astype(float)
    waiting = (rng.random(n) < .06).astype(float)
    sub_over = np.where(rng.random(n) < .1, rng.uniform(0.05, 1.0, n), 0.0)
    copay = rng.choice([0, 0, 0, 10, 20, 30], n).astype(float)
    share = rng.beta(1.5, 8, n)
    insurer = rng.choice(3, n).astype(float)
    vague = (rng.random(n) < .07).astype(float)
    linked_room = (cat == 0) | (cat == 1)
    z = (-3.2 + 5.5 * excluded + np.where(linked_room, 4.0 * np.minimum(over, 1.0) + 1.2 * (over > 0), 0)
         + 6.0 * waiting + 3.5 * np.minimum(sub_over, 1.0) + 1.0 * (sub_over > 0) + 0.045 * copay + 2.2 * vague
         + 0.25 * (insurer == 2) - 0.1 * (insurer == 0) + 0.6 * share)
    y = (rng.random(n) < 1 / (1 + np.exp(-z))).astype(int)
    X = np.column_stack([onehot, excluded, over, waiting, sub_over, copay, share, insurer, vague])
    return X, y


def train():
    X, y = make_training_data()
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=.25, random_state=1, stratify=y)
    rf = RandomForestClassifier(n_estimators=60, max_depth=8, min_samples_leaf=20, random_state=7, n_jobs=-1)
    rf.fit(Xtr, ytr)
    pr = rf.predict_proba(Xte)[:, 1]
    metrics = {"accuracy": accuracy_score(yte, pr > .5), "auc": roc_auc_score(yte, pr), "train_rows": len(Xtr),
               "test_rows": len(Xte), "trees": 60, "max_depth": 8, "rejection_rate": float(y.mean())}
    imp = pd.DataFrame({"feature": [NICE.get(f, f) for f in FEATURES], "importance": rf.feature_importances_}).sort_values("importance", ascending=False)
    return rf, metrics, imp


def make_scorer(rf):
    def score(f):
        x = [1.0 if c == f["cat"] else 0.0 for c in CATS] + [f["excluded"], f["room_over_cap"], f["waiting"], f["sub_over"],
                                                            f["copay"], f["share"], f["insurer"], f["vague"]]
        return float(rf.predict_proba(np.array([x]))[0, 1])
    return score


def make_claims(n=3000, seed=42):
    rng = np.random.default_rng(seed + 1)
    INS = ["Public sector", "Private general", "Standalone health"]
    ROOMS = [("General ward", 2500), ("Twin sharing", 4500), ("Single private", 7500), ("Deluxe", 11000), ("ICU", 14000)]
    rows = []
    for i in range(n):
        ins = rng.choice(3, p=[.35, .4, .25]); r = rng.choice(5, p=[.18, .3, .32, .12, .08])
        days = int(rng.integers(2, 8)); cap = rng.choice([3000, 5000, 7500, 10000, 0], p=[.2, .3, .2, .1, .2])
        rent = ROOMS[r][1] * rng.uniform(.85, 1.2); ratio = (cap / rent) if cap and rent > cap else 1.0
        room = rent * days; linked = room * rng.uniform(1.5, 3.5); cons = rng.uniform(4000, 15000)
        meds = rng.uniform(15000, 80000); diag = rng.uniform(8000, 40000); admin = rng.uniform(500, 4000)
        billed = room + linked + cons + meds + diag + admin
        ded = {"Room-rent proportionate cut": (room + linked) * (1 - ratio),
               "Non-payable consumables": cons * rng.uniform(.6, 1) if rng.random() < .85 else 0,
               "Admin & registration": admin if rng.random() < .7 else 0,
               "Sub-limit exceeded": billed * rng.uniform(.05, .25) if rng.random() < .08 else 0,
               "Waiting period": billed if rng.random() < .025 else 0}
        if ded["Waiting period"]:
            ded = {k: (v if k == "Waiting period" else 0) for k, v in ded.items()}
        cp = rng.choice([0, 0, 10, 20], p=[.5, .2, .2, .1])
        ded["Co-pay"] = max(billed - sum(ded.values()), 0) * cp / 100
        for reason, amt in ded.items():
            rows.append({"claim_id": f"C{i:04d}", "insurer_type": INS[ins], "room_type": ROOMS[r][0], "reason": reason,
                         "amount_lost": round(amt), "billed": round(billed), "days": days})
    return pd.DataFrame(rows)
