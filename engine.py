"""ClaimShield engine: keyword readers (AI fallback), policy rules engine, what-if."""
import re

WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
CATS = {"room": "Room rent", "icu": "ICU", "linked": "Doctor / OT / nursing", "consumable": "Consumables",
        "medicine": "Medicines", "diagnostic": "Diagnostics", "implant": "Implant", "admin": "Admin charges"}


def num(s):
    return float(re.sub(r"[,\s]", "", str(s)))


def fmt(n):
    """Indian digit grouping: 200000 -> 2,00,000"""
    if n is None:
        return "—"
    n = int(round(n))
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = head + "," + tail
    return ("-" if n < 0 else "") + s


# ---------------- Keyword reader: policy ----------------
def keyword_policy(text):
    t = re.sub(r"\s+", " ", text)
    t = re.sub(r"\b(Rs|No|Sr|Mr|Mrs|Dr)\.\s*", r"\1 ", t, flags=re.I)
    low = t.lower()

    def sent(pat):
        m = re.search(r"[^.]*" + pat + r"[^.]*\.", t, re.I)
        return m.group(0).strip()[-400:] if m else ""

    p = {"insurer": None, "plan": None, "sum_insured": None, "room_cap": {"type": "none", "value": None},
         "icu_cap": {"type": "none", "value": None}, "proportionate_deduction": False, "copay_pct": 0,
         "consumables_excluded": False, "nonpayable_items": [], "initial_waiting_days": None, "ped_months": None,
         "waiting_periods": [], "sublimits": [], "clauses": {}}
    m = re.search(r"sum insured[^.]{0,40}?(?:\brs\.?|₹|\binr)\s*(\d[\d,]*)", t, re.I)
    if m:
        p["sum_insured"] = num(m.group(1))
    m = re.search(r"([A-Z][\w&]+(?: [A-Z][\w&]+){0,3}) [—-] Policy Wording", t)
    if m:
        p["plan"] = m.group(1)

    s = sent(r"(?:room rent|room,? boarding|boarding and nursing|room and boarding)[^.]*?(?:\brs\b|₹|\binr\b|%)")
    if s:
        p["clauses"]["room"] = s
        r = re.search(r"([\d.]+)\s*%\s*of (?:the )?sum insured", s, re.I)
        if r:
            p["room_cap"] = {"type": "percent_si", "value": float(r.group(1))}
        else:
            r = re.search(r"(?:\brs\.?|₹|\binr)\s*(\d[\d,]*)", s, re.I)
            if r:
                p["room_cap"] = {"type": "amount", "value": num(r.group(1))}
    s = sent(r"(?:proportion|same proportion)")
    if s:
        p["proportionate_deduction"] = True
        p["clauses"]["proportionate"] = s
    for s in re.findall(r"[^.]*co-?pay(?:ment)?[^.]*\.", t, re.I):
        r = re.search(r"(\d+)\s*%", s)
        if r and not re.search(r"\bno co-?pay|additional|aged?\b|years? (?:or|and) above|senior", s, re.I):
            p["copay_pct"] = float(r.group(1)); p["clauses"]["copay"] = s.strip()[:220]; break
    else:
        s = sent(r"co-?pay(?:ment)?")
        if s:
            p["clauses"]["copay"] = s
    s = sent(r"(?:non-payable|not payable|not covered|coverage is not available)") or sent(r"consumables")
    if s:
        p["clauses"]["consumables"] = s
    cons_sents = " ".join(re.findall(r"[^.]*consumables[^.]*\.", t, re.I))
    p["consumables_excluded"] = bool(re.search(r"not (?:be )?payable|non-payable|excluded|not covered|coverage is not available", cons_sents, re.I))
    for k in ["gloves", "masks", "ppe kit", "syringes", "gauze", "cotton", "admission kit", "registration charges",
              "documentation charges", "attendant food", "toiletries", "sundries"]:
        if k in low:
            p["nonpayable_items"].append(k)

    m = re.search(r"initial waiting period[^.]*?(\d+)\s*days", t, re.I)
    if m:
        p["initial_waiting_days"] = int(m.group(1))
    m = re.search(r"pre-existing[^.]*?(\d+)\s*months", t, re.I)
    if m:
        p["ped_months"] = int(m.group(1))
    conds = ["cataract", "hernia", "gall bladder stones", "cholecystectomy", "hydrocele", "benign prostatic hypertrophy", "joint replacement", "gall bladder", "cholelithiasis",
             "sinusitis", "hysterectomy", "piles", "fistula", "kidney stone", "tonsillectomy", "varicose veins"]
    wait_sents = re.findall(r"[^.]*(?:waiting period of|until the expiry of|months of continuous coverage)[^.]*\.(?:[^.]*\.){0,1}", t, re.I)
    for s in wait_sents:
        r = re.search(r"(?:waiting period of|expiry of)\s*(\d+|one|two|three|four)\s*(months?|years?)", s, re.I)
        if not r or re.search(r"pre-existing", s[:r.start()][-120:], re.I):
            continue
        s = s[:r.end() + 400]
        n = WORDNUM.get(r.group(1).lower()) or int(r.group(1))
        months = n * 12 if "year" in r.group(2).lower() else n
        for c in conds:
            if c in s.lower() and not any(w["condition"] == c for w in p["waiting_periods"]):
                p["waiting_periods"].append({"condition": c, "months": months})
        if any(c in s.lower() for c in conds):
            p["clauses"].setdefault("waiting", s.strip()[:220])
    for c in ["cataract", "knee replacement", "hip replacement", "hernia", "hysterectomy"]:
        r = re.search(c + r"[^.]{0,60}?(?:\brs\.?|₹|\binr)\s*(\d[\d,]*)", t, re.I)
        if r:
            p["sublimits"].append({"procedure": c, "amount": num(r.group(1))})
            p["clauses"].setdefault("sublimits", sent(c + r"[^.]{0,60}?(?:rs|₹|inr)\s*[\d,]+"))
    return p


# ---------------- Keyword reader: estimate ----------------
def categorize(d):
    d = d.lower()
    rules = [("admin", r"registration|admission charge|documentation|file charge|service charge|attendant|sundr|misc"),
             ("consumable", r"consumable|glove|ppe|syringe|gauze|kit|disposable"),
             ("icu", r"\bicu\b|intensive care|ccu|hdu"),
             ("room", r"room|ward|bed charge|boarding"),
             ("medicine", r"pharmacy|medicine|drug|eye drop|injection"),
             ("diagnostic", r"investigation|lab|x-?ray|scan|ultrasound|\bct\b|mri|diagnostic|ecg|pathology|blood test"),
             ("implant", r"\bimplant|\blens\b|\biol\b|stent|prosthe|\bplates?\b|\bscrews?\b|\bmesh\b")]
    for cat, pat in rules:
        if re.search(pat, d):
            return cat
    return "linked"


def keyword_estimate(text):
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    items = []
    for l in lines:
        if re.search(r"total", l, re.I):
            continue
        m = re.match(r"^(?:\d{1,2}[.)]?\s+)?(.*?[a-zA-Z].*?)\s+(?:rs\.?|₹|inr)?\s*(\d{1,3}(?:,\d{2,3})+|\d{3,7})(?:\.\d{2})?$", l, re.I)
        if m and num(m.group(2)) >= 100:
            items.append({"description": re.sub(r"^(?:[^A-Za-z(]+|[a-z]\s+)", "", m.group(1).strip()), "amount": num(m.group(2)), "category": categorize(m.group(1))})
    flat = re.sub(r"\s+", " ", text)

    def g(pat):
        m = re.search(pat, flat, re.I)
        return m.group(1).strip() if m else None

    rent, days = g(r"(?:@|rs\.?|₹)\s*([\d,]+)\s*(?:/-)?\s*(?:per day|/day)"), g(r"(\d+)\s*days?")
    return {"hospital": lines[0] if lines else None,
            "patient": g(r"patient(?: name)?\s*:?\s*(.+?)(?= proposed| room| age|$)"),
            "procedure": g(r"procedure\s*:?\s*(.+?)(?= room category| expected| consultant| date|$)"),
            "room_type": g(r"room category\s*:?\s*(.+?)(?= expected|$)"),
            "room_rent_per_day": num(rent) if rent else None, "days": int(days) if days else None, "items": items}


# ---------------- Rules engine ----------------
SYN = {
    "gall bladder": ["cholecyst", "gall bladder", "gallbladder", "gall stone", "gallstone", "cholelithiasis"],
    "cholelithiasis": ["cholecyst", "gall bladder", "gallbladder", "gall stone", "gallstone", "cholelithiasis"],
    "cataract": ["cataract", "phaco", "iol", "intraocular"],
    "hernia": ["hernia", "hernioplasty", "herniorrhaphy"],
    "joint replacement": ["joint replacement", "knee replacement", "hip replacement", "arthroplasty", "tkr", "thr"],
    "knee replacement": ["knee replacement", "tkr", "knee arthroplasty"],
    "hysterectomy": ["hysterectomy"], "piles": ["piles", "haemorrhoid", "hemorrhoid"], "fistula": ["fistula"],
    "sinusitis": ["sinus", "fess"], "benign prostatic hypertrophy": ["prostat", "turp", "bph"],
}


def matches(cond, proc):
    if not proc:
        return False
    c, p = cond.lower(), proc.lower()
    key = next((k for k in SYN if k in c), None)
    return any(w in p for w in (SYN[key] if key else [c]))


def cap_value(cap, si):
    if not cap or cap.get("type") == "none" or not cap.get("value"):
        return None
    return (si or 0) * cap["value"] / 100 if cap["type"] == "percent_si" else cap["value"]


def analyze(policy, est, ctx, scorer=None):
    si = policy.get("sum_insured")
    cap = cap_value(policy.get("room_cap"), si)
    items = [dict(i) for i in est["items"]]
    days = est.get("days") or 1
    rent = est.get("room_rent_per_day")
    if not rent:
        r = next((i for i in items if i["category"] == "room"), None)
        if r:
            rent = r["amount"] / days
    ratio = cap / rent if cap and rent and rent > cap else 1.0
    proc = " ".join([est.get("procedure") or ""] + [i["description"] for i in items])
    years = float(ctx.get("years_held", 5))
    total = sum(i["amount"] for i in items)
    cl = policy.get("clauses") or {}
    np_items = [s.lower() for s in policy.get("nonpayable_items") or []]

    wait = next((w for w in policy.get("waiting_periods") or [] if matches(w["condition"], proc) and w["months"] > years * 12), None)
    ped_hit = ctx.get("pre_existing") and policy.get("ped_months") and policy["ped_months"] > years * 12
    sub = next((s for s in policy.get("sublimits") or [] if matches(s["procedure"], est.get("procedure") or proc)), None)
    copay = float(policy.get("copay_pct") or 0)

    for it in items:
        d = []
        if wait or ped_hit:
            d.append({"reason": f"Waiting period: {wait['condition']} ({wait['months']} months)" if wait else "Pre-existing disease waiting period",
                      "amt": it["amount"], "clause": cl.get("waiting", "")})
        else:
            desc = it["description"].lower()
            np_hit = next((k for k in np_items if len(k) > 3 and re.sub(r" charges?$", "", k) in desc), None)
            if it["category"] == "consumable" and policy.get("consumables_excluded"):
                d.append({"reason": "Non-payable consumables", "amt": it["amount"], "clause": cl.get("consumables", "")})
            elif it["category"] == "admin" and (np_hit or policy.get("consumables_excluded")):
                d.append({"reason": "Non-payable admin charge", "amt": it["amount"], "clause": cl.get("consumables", "")})
            elif np_hit:
                d.append({"reason": f"Non-payable item ({np_hit})", "amt": it["amount"], "clause": cl.get("consumables", "")})
            elif ratio < 1 and it["category"] == "room":
                d.append({"reason": f"Room rent ₹{fmt(rent)}/day above ₹{fmt(cap)} cap", "amt": it["amount"] * (1 - ratio), "clause": cl.get("room", "")})
            elif ratio < 1 and it["category"] in ("linked", "icu") and policy.get("proportionate_deduction", True):
                d.append({"reason": f"Proportionate cut {100 * (1 - ratio):.1f}% (linked to room)", "amt": it["amount"] * (1 - ratio),
                          "clause": cl.get("proportionate") or cl.get("room", "")})
        it["ded"] = d

    left = lambda i: i["amount"] - sum(x["amt"] for x in i["ded"])
    admissible = lambda: sum(left(i) for i in items)
    sub_over = 0.0
    if sub and not wait:
        adm = admissible()
        if adm > sub["amount"]:
            sub_over = adm / sub["amount"] - 1
            excess = adm - sub["amount"]
            for i in items:
                l = left(i)
                if l > 0:
                    i["ded"].append({"reason": f"Sub-limit: {sub['procedure']} capped at ₹{fmt(sub['amount'])}", "amt": excess * l / adm, "clause": cl.get("sublimits", "")})
    if si and not wait:
        adm = admissible()
        if adm > si:
            for i in items:
                l = left(i)
                if l > 0:
                    i["ded"].append({"reason": "Above sum insured", "amt": (adm - si) * l / adm, "clause": ""})
    if copay and not wait:
        for i in items:
            l = left(i)
            if l > 0:
                i["ded"].append({"reason": f"Co-payment {copay:g}%", "amt": l * copay / 100, "clause": cl.get("copay", "")})

    for i in items:
        i["at_risk"] = round(sum(x["amt"] for x in i["ded"]))
        cat = "linked" if i["category"] == "icu" else i["category"]
        feats = {"cat": cat, "excluded": int(any("Non-payable" in x["reason"] for x in i["ded"])),
                 "room_over_cap": max(0.0, rent / cap - 1) if cap and rent else 0.0, "waiting": int(bool(wait or ped_hit)),
                 "sub_over": sub_over, "copay": copay, "share": i["amount"] / total if total else 0,
                 "insurer": ctx.get("insurer_type", 1), "vague": int(bool(re.search(r"misc|sundr|other charges", i["description"], re.I)))}
        i["prob"] = scorer(feats) if scorer else 0.0
        share = i["at_risk"] / i["amount"] if i["amount"] else 0
        i["status"] = "Likely rejected" if share >= 0.5 or i["prob"] >= 0.6 else "Check" if i["at_risk"] > 0 or i["prob"] >= 0.3 else "Safe"
    at_risk = sum(i["at_risk"] for i in items)
    return {"rows": items, "total": total, "at_risk": at_risk, "payable": total - at_risk, "cap": cap, "rent": rent,
            "ratio": ratio, "days": days, "wait": wait, "sub": sub, "copay": copay}


def with_room(est, new_rent):
    days = est.get("days") or 1
    e = dict(est)
    e["room_rent_per_day"] = new_rent
    e["items"] = [dict(i, amount=new_rent * days) if i["category"] == "room" else dict(i) for i in est["items"]]
    return e
