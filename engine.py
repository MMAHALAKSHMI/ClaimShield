"""ClaimShield engine: keyword readers (AI fallback), policy rules engine, what-if."""
import re

WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
RULE_KEYS = ["room_cap", "icu_cap", "proportionate", "copay", "senior_copay", "consumables", "initial_waiting", "waiting", "sublimits"]
RULE_LABELS = {"room_cap": "Room-rent cap", "icu_cap": "ICU cap", "proportionate": "Proportionate deduction", "copay": "Co-payment",
               "senior_copay": "Age-based co-payment", "consumables": "Consumables cover", "initial_waiting": "Initial waiting period",
               "waiting": "Specific-disease waiting periods", "sublimits": "Sub-limits"}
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
        if not m:
            return ""
        s_ = m.group(0).strip()
        k = re.search(pat, s_, re.I)
        start = k.start() if k and k.start() > 80 else 0  # start the quote near the rule, not at a long preamble
        return s_[start:][:400]

    p = {"insurer": None, "plan": None, "sum_insured": None, "room_cap": {"type": "none", "value": None},
         "icu_cap": {"type": "none", "value": None}, "proportionate_deduction": False, "copay_pct": 0,
         "consumables_excluded": False, "nonpayable_items": [], "initial_waiting_days": None, "ped_months": None,
         "waiting_periods": [], "sublimits": [], "senior_copay": None, "clauses": {},
         "status": {k: "unknown" for k in RULE_KEYS}}
    st = p["status"]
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
        if p["room_cap"]["type"] != "none":
            st["room_cap"] = "confirmed"
    if re.search(r"no (?:capping|cap|limit|sub-?limit|restriction) on room rent|room rent[^.]{0,40}(?:no capping|no cap|no limit|without any (?:cap|limit))", t, re.I):
        st["room_cap"] = "not_applicable"; p["room_cap"] = {"type": "none", "value": None}
    s = sent(r"(?:\bicu\b|intensive care)[^.]*?(?:\brs\b|₹|\binr\b|%)")
    if s:
        p["clauses"]["icu"] = s
        r = re.search(r"(?:icu|intensive care)[^.]*?([\d.]+)\s*%\s*of (?:the )?sum insured", s, re.I)
        if r:
            p["icu_cap"] = {"type": "percent_si", "value": float(r.group(1))}
        else:
            r = re.search(r"(?:icu|intensive care)[^.]*?(?:\brs\.?|₹|\binr)\s*(\d[\d,]*)", s, re.I)
            if r:
                p["icu_cap"] = {"type": "amount", "value": num(r.group(1))}
        if p["icu_cap"]["type"] != "none":
            st["icu_cap"] = "confirmed"
    if re.search(r"no (?:capping|cap|limit) on icu|icu[^.]{0,40}(?:no capping|no cap|no limit|up to (?:the )?sum insured)", t, re.I):
        st["icu_cap"] = "not_applicable"; p["icu_cap"] = {"type": "none", "value": None}
    s = sent(r"(?:proportion|same proportion)")
    if s:
        p["proportionate_deduction"] = True
        p["clauses"]["proportionate"] = s
        st["proportionate"] = "confirmed"
    for s in re.findall(r"[^.]*co-?pay(?:ment)?[^.]*\.", t, re.I):
        r = re.search(r"(\d+)\s*%", s)
        if r and not re.search(r"\bno co-?pay|additional|aged?\b|years? (?:or|and) above|senior", s, re.I):
            p["copay_pct"] = float(r.group(1)); p["clauses"]["copay"] = s.strip()[:220]; st["copay"] = "confirmed"; break
    else:
        s = sent(r"co-?pay(?:ment)?")
        if s:
            p["clauses"]["copay"] = s
        if re.search(r"\bno co-?pay|without (?:any )?co-?pay|co-?pay(?:ment)? (?:is )?not applicable|zero co-?pay", t, re.I):
            st["copay"] = "not_applicable"
    for s in re.findall(r"[^.]*co-?pay(?:ment)?[^.]*\.", t, re.I):
        r, a = re.search(r"(\d+)\s*%", s), re.search(r"aged?\s*(\d{2})|(\d{2})\s*years? (?:or|and) above|above (\d{2}) years", s, re.I)
        if r and a and not re.search(r"\bno co-?pay|below", s, re.I):
            age = int(next(g for g in a.groups() if g))
            p["senior_copay"] = {"age": age, "pct": float(r.group(1)), "additional": bool(re.search(r"additional|further|over and above", s, re.I))}
            st["senior_copay"] = "confirmed"; p["clauses"]["senior"] = s.strip()[:300]; break
    s = (sent(r"consumables[^.]*(?:not (?:be )?payable|non-payable|not covered|excluded)") or sent(r"(?:not (?:be )?payable|non-payable)[^.]*consumables")
         or sent(r"(?:non-payable|not payable|not covered|coverage is not available)") or sent(r"consumables"))
    if s:
        p["clauses"]["consumables"] = s
    cons_sents = " ".join(re.findall(r"[^.]*consumables[^.]*\.", t, re.I))
    if re.search(r"consumables? (?:are|is|shall be) (?:payable|covered)|consumables? cover(?:age)? (?:is )?(?:opted|included)", t, re.I) and not re.search(r"not opted", t, re.I):
        p["consumables_excluded"] = False; st["consumables"] = "confirmed"
    elif re.search(r"not (?:be )?payable|non-payable|excluded|not covered|coverage is not available", cons_sents, re.I):
        p["consumables_excluded"] = True; st["consumables"] = "confirmed"
    for k in ["gloves", "masks", "ppe kit", "syringes", "gauze", "cotton", "admission kit", "registration charges",
              "documentation charges", "attendant food", "toiletries", "sundries"]:
        if k in low:
            p["nonpayable_items"].append(k)

    m = re.search(r"(?:initial waiting period|within)[^.]*?(\d+)\s*days[^.]*?(?:first policy|policy commencement|inception)|initial waiting period[^.]*?(\d+)\s*days", t, re.I)
    if m:
        p["initial_waiting_days"] = int(m.group(1) or m.group(2)); st["initial_waiting"] = "confirmed"
        p["clauses"]["initial"] = sent(r"(?:initial waiting period|\d+[- ]day waiting period|\d+ days from the (?:first )?policy)")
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
            p["clauses"].setdefault("waiting", s.strip()[:220]); st["waiting"] = "confirmed"
    for c in ["cataract", "knee replacement", "hip replacement", "hernia", "hysterectomy"]:
        r = re.search(c + r"[^.]{0,60}?(?:\brs\.?|₹|\binr)\s*(\d[\d,]*)", t, re.I)
        if r:
            p["sublimits"].append({"procedure": c, "amount": num(r.group(1))})
            p["clauses"].setdefault("sublimits", sent(c + r"[^.]{0,60}?(?:rs|₹|inr)\s*[\d,]+")); st["sublimits"] = "confirmed"
    if st["room_cap"] == "not_applicable":
        st["proportionate"] = "not_applicable"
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
    tot = g(r"total[a-z ]{0,30}?(?:rs\.?|₹|inr)?\s*(\d[\d,]{2,})")
    return {"hospital": lines[0] if lines else None,
            "patient": g(r"patient(?: name)?\s*:?\s*(.+?)(?= proposed| room| age|$)"),
            "procedure": g(r"procedure\s*:?\s*(.+?)(?= room category| expected| consultant| date|$)"),
            "room_type": g(r"room category\s*:?\s*(.+?)(?= expected|$)"),
            "room_rent_per_day": num(rent) if rent else None, "days": int(days) if days else None, "items": items,
            "stated_total": num(tot) if tot else None, "icu_days": None}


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
    if cap["type"] == "percent_si":
        return si * cap["value"] / 100 if si else None  # can't compute without the sum insured -> treated as unconfirmed
    return cap["value"]


def analyze(policy, est, ctx, scorer=None):
    """Apply policy rules to every estimate line.
    ctx: years_held, age, insurer_type, pre_existing, accident (bool), available_si (rupees, optional).
    Rules marked 'unknown' never reduce risk silently: they flag the items they could affect."""
    status = {k: "unknown" for k in RULE_KEYS}
    status.update(policy.get("status") or {})
    for key in ("room_cap", "icu_cap"):  # a %-of-sum-insured cap with no sum insured cannot be applied
        c = policy.get(key) or {}
        if c.get("type") == "percent_si" and c.get("value") and not policy.get("sum_insured"):
            status[key] = "unknown"
    si = policy.get("sum_insured")
    avail = ctx.get("available_si")  # None = not provided (use full SI); 0 = coverage exhausted
    if avail is None:
        avail = si
    cap = cap_value(policy.get("room_cap"), si)
    icu_cap = cap_value(policy.get("icu_cap"), si)
    items = [dict(i, amount=max(0.0, float(i.get("amount") or 0))) for i in est["items"]]  # no negative amounts
    days = est.get("days") or 1
    icu_days = est.get("icu_days") or days
    rent = est.get("room_rent_per_day")
    if not rent:
        room_total = sum(i["amount"] for i in items if i["category"] == "room")  # all room-rent lines together
        if room_total:
            rent = room_total / days
    ratio = cap / rent if cap and rent and rent > cap else 1.0
    proc = " ".join([est.get("procedure") or ""] + [i["description"] for i in items])
    years = float(ctx.get("years_held", 5))
    accident = bool(ctx.get("accident"))
    total = sum(i["amount"] for i in items)
    cl = policy.get("clauses") or {}
    np_items = [s.lower() for s in policy.get("nonpayable_items") or []]

    # --- waiting periods (accidents are exempt from initial and specific-disease waits; not from pre-existing) ---
    wait = None
    iw = policy.get("initial_waiting_days")
    if iw and years * 365 < iw and not accident:
        wait = {"condition": "initial waiting period", "months": round(iw / 30, 1), "label": f"Initial {int(iw)}-day waiting period"}
    if not wait and not accident:
        w = next((w for w in policy.get("waiting_periods") or [] if matches(w["condition"], proc) and w["months"] > years * 12), None)
        if w:
            wait = {**w, "label": f"Waiting period: {w['condition']} ({int(w['months'])} months)"}
    if not wait and ctx.get("pre_existing") and policy.get("ped_months") and policy["ped_months"] > years * 12:
        wait = {"condition": "pre-existing disease", "months": policy["ped_months"], "label": f"Pre-existing disease waiting ({int(policy['ped_months'])} months)"}
    sub = next((s for s in policy.get("sublimits") or [] if matches(s["procedure"], est.get("procedure") or proc)), None)

    # --- co-payment incl. age-based ---
    copay = float(policy.get("copay_pct") or 0)
    sc = policy.get("senior_copay")
    senior_applied = False
    if sc and ctx.get("age") and ctx["age"] >= sc.get("age", 999):
        copay = copay + sc["pct"] if sc.get("additional") else max(copay, sc["pct"])
        senior_applied = True
    copay = min(max(copay, 0.0), 100.0)  # a co-payment can never exceed the bill

    for it in items:
        d, flags = [], []
        if wait:
            d.append({"reason": wait["label"], "amt": it["amount"], "clause": cl.get("waiting", "")})
        else:
            desc = it["description"].lower()
            np_hit = next((k for k in np_items if len(k) > 3 and re.sub(r" charges?$", "", k) in desc), None)
            cat = it["category"]
            if cat == "consumable" and policy.get("consumables_excluded"):
                d.append({"reason": "Non-payable consumables", "amt": it["amount"], "clause": cl.get("consumables", "")})
            elif cat == "admin" and (np_hit or policy.get("consumables_excluded")):
                d.append({"reason": "Non-payable admin charge", "amt": it["amount"], "clause": cl.get("consumables", "")})
            elif np_hit:
                d.append({"reason": f"Non-payable item ({np_hit})", "amt": it["amount"], "clause": cl.get("consumables", "")})
            elif cat == "icu":
                if not icu_cap and status.get("icu_cap") == "unknown":
                    flags.append("ICU limit not confirmed in policy — verify")
            elif ratio < 1 and cat == "room":
                d.append({"reason": f"Room rent ₹{fmt(rent)}/day above ₹{fmt(cap)} cap", "amt": it["amount"] * (1 - ratio), "clause": cl.get("room", "")})
            elif ratio < 1 and cat == "linked" and policy.get("proportionate_deduction", True):
                d.append({"reason": f"Proportionate cut {100 * (1 - ratio):.1f}% (linked to room)", "amt": it["amount"] * (1 - ratio),
                          "clause": cl.get("proportionate") or cl.get("room", "")})
            if cat in ("room", "linked") and status.get("room_cap") == "unknown" and not cap:
                flags.append("Room-rent cap not confirmed in policy — verify" if (policy.get("room_cap") or {}).get("type") != "percent_si"
                             else "Room cap is a % of sum insured, but the sum insured is missing — verify")
            if cat in ("consumable", "admin") and status.get("consumables") == "unknown" and not d:
                flags.append("Consumables / non-payable rules not confirmed — verify")
        it["ded"], it["flags"] = d, flags

    # ICU cap applies once to ALL ICU lines for the stay, then the excess is shared across those lines
    icu_lines = [i for i in items if i["category"] == "icu" and not i["ded"]]
    if icu_cap and icu_lines and not wait:
        icu_total = sum(i["amount"] for i in icu_lines)
        excess = icu_total - icu_cap * icu_days
        if excess > 0:
            for i in icu_lines:
                i["ded"].append({"reason": f"ICU above ₹{fmt(icu_cap)}/day cap ({icu_days} day(s), all ICU lines)",
                                 "amt": excess * i["amount"] / icu_total, "clause": cl.get("icu", "")})

    # claim-wide rules that could not be confirmed: never call an item eligible
    global_unknown = [RULE_LABELS[k] for k in ("initial_waiting", "waiting", "copay", "sublimits") if status.get(k) == "unknown"]
    if (ctx.get("age") or 0) >= 60 and status.get("senior_copay") == "unknown" and not senior_applied:
        global_unknown.append(RULE_LABELS["senior_copay"])  # seniors: an unconfirmed age-based co-pay matters
    if global_unknown and not wait:
        for i in items:
            i["flags"].append("Not confirmed: " + ", ".join(global_unknown).lower())

    left = lambda i: i["amount"] - sum(x["amt"] for x in i["ded"])
    admissible = lambda: sum(left(i) for i in items)

    def spread(amount, reason, clause):
        adm = admissible()
        if adm <= 0 or amount <= 0:
            return
        for i in items:
            l = left(i)
            if l > 0:
                i["ded"].append({"reason": reason, "amt": amount * l / adm, "clause": clause})

    sub_over = 0.0
    if sub and not wait:
        adm = admissible()
        if adm > sub["amount"]:
            sub_over = adm / sub["amount"] - 1
            spread(adm - sub["amount"], f"Sub-limit: {sub['procedure']} capped at ₹{fmt(sub['amount'])}", cl.get("sublimits", ""))
    if avail is not None and not wait:
        adm = admissible()
        if adm > avail:
            spread(adm - avail, "Sum insured exhausted" if avail == 0 else f"Above available sum insured (₹{fmt(avail)})", "")
    if copay and not wait:
        for i in items:
            l = left(i)
            if l > 0:
                i["ded"].append({"reason": f"Co-payment {copay:g}%" + (" (incl. age-based)" if senior_applied else ""), "amt": l * copay / 100, "clause": cl.get("copay", "")})

    for i in items:
        i["at_risk"] = min(i["amount"], sum(x["amt"] for x in i["ded"]))  # full precision; rounded only for display
        cat = "linked" if i["category"] == "icu" else i["category"]
        feats = {"cat": cat, "excluded": int(any("Non-payable" in x["reason"] for x in i["ded"])),
                 "room_over_cap": max(0.0, rent / cap - 1) if cap and rent else 0.0, "waiting": int(bool(wait)),
                 "sub_over": sub_over, "copay": copay, "share": i["amount"] / total if total else 0,
                 "insurer": ctx.get("insurer_type", 1), "vague": int(bool(re.search(r"misc|sundr|other charges", i["description"], re.I)))}
        i["prob"] = scorer(feats) if scorer else 0.0
        # Contractual status comes ONLY from the rules engine; the ML score is shown separately and never changes it
        share = i["at_risk"] / i["amount"] if i["amount"] else 0
        i["status"] = ("Potentially non-payable" if share >= 0.995 else
                       "Partially payable" if i["at_risk"] > 0.005 else
                       "Verification required" if i["flags"] else "Eligible under verified rules")
    at_risk = round(sum(i["at_risk"] for i in items), 2)
    unknowns = [RULE_LABELS[k] for k in RULE_KEYS if status.get(k) == "unknown" and (k != "senior_copay" or (ctx.get("age") or 0) >= 60)]
    stated = est.get("stated_total")
    recon = None if not stated else {"stated": stated, "sum": total, "diff": stated - total, "ok": abs(stated - total) <= max(1, 0.005 * stated)}
    return {"rows": items, "total": total, "at_risk": at_risk, "payable": total - at_risk, "cap": cap, "icu_cap": icu_cap, "rent": rent,
            "ratio": ratio, "days": days, "wait": wait, "sub": sub, "copay": copay, "senior_applied": senior_applied,
            "unknowns": unknowns, "status": status, "recon": recon, "avail": avail}


def with_room(est, new_rent):
    """Same estimate at a different room rent. Multiple room-rent lines are scaled together so the room total = new rent x days."""
    days = est.get("days") or 1
    e = dict(est)
    e["room_rent_per_day"] = new_rent
    room_total = sum(i["amount"] for i in est["items"] if i["category"] == "room")
    f = (new_rent * days / room_total) if room_total else 1
    e["items"] = [dict(i, amount=i["amount"] * f) if i["category"] == "room" else dict(i) for i in est["items"]]
    if e.get("stated_total"):
        e["stated_total"] = None  # the printed total no longer applies to a hypothetical
    return e
