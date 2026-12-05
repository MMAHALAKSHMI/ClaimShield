"""ClaimShield AI reading: sends the PDF to Google Gemini (free tier) and gets structured JSON back.
Gemini reads scanned PDFs too (built-in OCR)."""
import base64, json, re, requests

MODELS = ["gemini-3.5-flash", "gemini-3.6-flash", "gemini-flash-latest", "gemini-2.5-flash"]

POLICY_PROMPT = """You are an Indian health-insurance policy analyst. Read the attached policy wording and extract the rules that decide how much of a hospital bill will be paid.
Return ONLY a JSON object with exactly these keys:
{"insurer": string|null, "plan": string|null, "sum_insured": number|null,
 "room_cap": {"type": "amount"|"percent_si"|"none", "value": number|null},
 "icu_cap": {"type": "amount"|"percent_si"|"none", "value": number|null},
 "proportionate_deduction": boolean,
 "copay_pct": number,
 "consumables_excluded": boolean,
 "nonpayable_items": [string],
 "initial_waiting_days": number|null, "ped_months": number|null,
 "waiting_periods": [{"condition": string, "months": number}],
 "sublimits": [{"procedure": string, "amount": number}],
 "senior_copay": {"age": number, "pct": number, "additional": boolean}|null,
 "status": {"room_cap": S, "icu_cap": S, "proportionate": S, "copay": S, "senior_copay": S, "consumables": S, "initial_waiting": S, "waiting": S, "sublimits": S},
 "clauses": {"room": string, "icu": string, "proportionate": string, "copay": string, "senior": string, "consumables": string, "initial": string, "waiting": string, "sublimits": string}}
where each S is "confirmed" (the policy states this rule and you extracted it), "not_applicable" (the policy explicitly says there is no such limit, e.g. "no room rent capping", "no co-payment"), or "unknown" (you could not find it). NEVER use not_applicable just because a rule is missing — use unknown.
Rules: room_cap is the per-day limit for a normal room (percent_si if stated as % of sum insured). proportionate_deduction is true if associated charges are reduced when room rent exceeds the limit. copay_pct is the co-payment on every claim (0 if none). Age-based co-pay goes in senior_copay (additional=true if it is on top of the general co-pay). consumables_excluded is true if consumables are not payable. One waiting_periods entry per specific disease or procedure. Each clauses value is a short exact quote (max 30 words) from the policy, or "". Convert amounts like "Rs. 1,50,000" to 150000."""

ESTIMATE_PROMPT = """You are reading an Indian hospital cost estimate / pro-forma bill (it may be a scan). Extract every line item.
Return ONLY a JSON object:
{"hospital": string|null, "patient": string|null, "procedure": string|null, "room_type": string|null,
 "room_rent_per_day": number|null, "days": number|null, "icu_days": number|null,
 "stated_total": number|null,       // the TOTAL printed on the document, exactly as written
 "items": [{"description": string, "amount": number,
            "category": "room"|"icu"|"linked"|"consumable"|"medicine"|"diagnostic"|"implant"|"admin"}]}
Categories: room = room/bed rent; icu = ICU; linked = doctor/surgeon/anaesthetist fees, OT, nursing, procedure charges; consumable = gloves, PPE, syringes, kits; medicine = pharmacy; diagnostic = lab/imaging/investigations; implant = lens/IOL, stent, prosthesis; admin = registration, admission, documentation, service charges. Do not include the total row."""


def extract(kind, pdf_bytes, api_key, model=None, timeout=90):
    """Returns (data_dict, model_used). Raises on failure."""
    prompt = POLICY_PROMPT if kind == "policy" else ESTIMATE_PROMPT
    body = {"contents": [{"parts": [{"inline_data": {"mime_type": "application/pdf", "data": base64.b64encode(pdf_bytes).decode()}},
                                    {"text": prompt}]}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}}
    last = None
    for m in ([model] if model else []) + MODELS:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                          headers={"x-goog-api-key": api_key, "Content-Type": "application/json"}, json=body, timeout=timeout)
        if r.status_code in (404, 429, 503):  # model not available / busy on free tier -> try the next one
            last = f"{m}: HTTP {r.status_code}"
            continue
        r.raise_for_status()
        txt = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
        s, e = txt.find("{"), txt.rfind("}")
        return json.loads(txt[s:e + 1]), m
    raise RuntimeError(last or "No Gemini model available")


def _n(v):
    try:
        return float(re.sub(r"[,\s₹]", "", str(v))) if v not in (None, "") else None
    except ValueError:
        return None


def clean_policy(p):
    def cap(c):
        c = c or {}
        return {"type": c.get("type"), "value": _n(c.get("value"))} if c.get("type") in ("amount", "percent_si") and _n(c.get("value")) else {"type": "none", "value": None}
    return {**p, "sum_insured": _n(p.get("sum_insured")), "room_cap": cap(p.get("room_cap")), "icu_cap": cap(p.get("icu_cap")),
            "copay_pct": _n(p.get("copay_pct")) or 0, "proportionate_deduction": p.get("proportionate_deduction") is not False,
            "consumables_excluded": bool(p.get("consumables_excluded")), "nonpayable_items": list(p.get("nonpayable_items") or []),
            "waiting_periods": [{"condition": w["condition"], "months": _n(w.get("months"))} for w in p.get("waiting_periods") or [] if w.get("condition") and _n(w.get("months"))],
            "sublimits": [{"procedure": s["procedure"], "amount": _n(s.get("amount"))} for s in p.get("sublimits") or [] if s.get("procedure") and _n(s.get("amount"))],
            "ped_months": _n(p.get("ped_months")), "initial_waiting_days": _n(p.get("initial_waiting_days")),
            "senior_copay": _senior(p.get("senior_copay")), "clauses": p.get("clauses") or {}, "status": _status(p)}


RULES = ["room_cap", "icu_cap", "proportionate", "copay", "senior_copay", "consumables", "initial_waiting", "waiting", "sublimits"]


def _senior(sc):
    if not isinstance(sc, dict) or not _n(sc.get("age")) or not _n(sc.get("pct")):
        return None
    return {"age": _n(sc["age"]), "pct": _n(sc["pct"]), "additional": bool(sc.get("additional"))}


def _status(p):
    """Never let a missing rule read as 'no restriction': default unknown, confirmed only when a value was extracted."""
    raw = p.get("status") if isinstance(p.get("status"), dict) else {}
    st = {k: raw.get(k) if raw.get(k) in ("confirmed", "not_applicable", "unknown") else "unknown" for k in RULES}
    has = {"room_cap": (p.get("room_cap") or {}).get("type") in ("amount", "percent_si"),
           "icu_cap": (p.get("icu_cap") or {}).get("type") in ("amount", "percent_si"),
           "copay": bool(_n(p.get("copay_pct"))), "senior_copay": bool(p.get("senior_copay")),
           "waiting": bool(p.get("waiting_periods")), "sublimits": bool(p.get("sublimits")),
           "initial_waiting": bool(_n(p.get("initial_waiting_days")))}
    for k, v in has.items():
        if v:
            st[k] = "confirmed"
        elif st[k] == "confirmed":  # model claimed confirmed but gave no value
            st[k] = "unknown"
    return st


def clean_estimate(e, categorize):
    cats = {"room", "icu", "linked", "consumable", "medicine", "diagnostic", "implant", "admin"}
    items = [{"description": str(i["description"]), "amount": _n(i.get("amount")),
              "category": i.get("category") if i.get("category") in cats else categorize(str(i["description"]))}
             for i in e.get("items") or [] if i.get("description") and _n(i.get("amount"))]
    d, icu = _n(e.get("days")), _n(e.get("icu_days"))
    return {**e, "items": items, "room_rent_per_day": _n(e.get("room_rent_per_day")), "days": int(d) if d else None,
            "icu_days": int(icu) if icu else None, "stated_total": _n(e.get("stated_total"))}


def _words(x):
    return re.findall(r"[a-z0-9]+", str(x).lower().replace("rs.", "rs"))


def verify_quote(quote, pages):
    """Check an extracted clause against the PDF's own text. Returns (page_number or None, match_ratio)."""
    w = _words(quote)
    if len(w) < 4:
        return None, 0.0
    n = 4 if len(w) < 12 else 5
    grams = {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}
    best = (None, 0.0)
    for pi, txt in enumerate(pages, 1):
        pw = " " + " ".join(_words(txt)) + " "
        hit = sum(1 for g in grams if f" {g} " in pw) / len(grams)
        if hit > best[1]:
            best = (pi, hit)
    return (best[0], best[1]) if best[1] >= 0.6 else (None, best[1])


ASK_PROMPT = """You are ClaimShield's policy assistant for an Indian health-insurance customer. The attached PDF is their policy wording.
Answer the user's question using ONLY this policy{ctx_note}. Rules:
- Start with a direct answer in 1-2 plain sentences (Yes / No / Partly, with the rupee limit or condition).
- Then quote the exact supporting clause in a markdown blockquote (max 40 words) and name its section/clause number if present.
- If the policy does not say, reply that the policy wording does not cover it and suggest asking the insurer/TPA.
- No legal or financial advice beyond what the policy states. Keep it under 120 words."""


def ask(pdf_bytes, history, question, api_key, context="", model=None, timeout=90):
    """history: list of {"role": "user"|"assistant", "content": str}. Returns (answer, model_used)."""
    note = f". The user's current hospital estimate analysis is: {context}" if context else ""
    contents = [{"role": "user", "parts": [{"inline_data": {"mime_type": "application/pdf", "data": base64.b64encode(pdf_bytes).decode()}},
                                            {"text": ASK_PROMPT.format(ctx_note=note)}]},
                {"role": "model", "parts": [{"text": "Understood. Ask me anything about this policy."}]}]
    for h in history[-8:]:
        contents.append({"role": "model" if h["role"] == "assistant" else "user", "parts": [{"text": h["content"]}]})
    contents.append({"role": "user", "parts": [{"text": question}]})
    body = {"contents": contents, "generationConfig": {"temperature": 0.1}}
    last = None
    for m in ([model] if model else []) + MODELS:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                          headers={"x-goog-api-key": api_key, "Content-Type": "application/json"}, json=body, timeout=timeout)
        if r.status_code in (404, 429, 503):
            last = f"{m}: HTTP {r.status_code}"
            continue
        r.raise_for_status()
        return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"]).strip(), m
    raise RuntimeError(last or "No Gemini model available")


STOP = set("a an the is are was were be been my me i we our you your it its of to in on for with and or not no do does did can could will would "
           "should what which who how when where why if this that these those any all there their have has had by from as at up per under policy covered cover".split())


def keyword_answer(policy_text, question, k=3):
    """Offline fallback: return the k policy sentences that best match the question."""
    t = re.sub(r"\s+", " ", policy_text)
    t = re.sub(r"\b(Rs|No|Dr|Mr|Mrs|Sr|i\.e|e\.g|viz)\.\s*", lambda m: m.group(1).replace(".", "") + " ", t, flags=re.I)
    t = re.sub(r"\b([A-Z]?\d+)\.(?=\d|\s[A-Z])", r"\1", t)
    sents = [s.strip() for s in re.split(r"(?<=[.;])\s+", t) if 30 < len(s.strip()) < 700]
    norm = lambda x: re.sub(r"co-?pay", "copay", x.lower())
    q = {w for w in re.findall(r"[a-z]+", norm(question)) if w not in STOP and len(w) > 2}
    if not q:
        return []
    scored = []
    for s in sents:
        words = set(re.findall(r"[a-z]+", norm(s)))
        score = sum(1 for w in q if w in words or any(x.startswith(w[:5]) for x in words))
        if score:
            scored.append((score, s))
    return [s for _, s in sorted(scored, key=lambda t: -t[0])[:k]]
