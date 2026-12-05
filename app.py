"""ClaimShield — know your insurance rejection before you're discharged.
Streamlit app: upload policy + hospital estimate -> AI reads both -> rules engine + Random Forest -> risk report."""
import io
from pathlib import Path

import altair as alt
import pymupdf as fitz  # PyMuPDF
import pandas as pd
import streamlit as st

import streamlit.components.v1 as components

import ai
import ml
import report
import ui
from engine import CATS, analyze, categorize, fmt, keyword_estimate, keyword_policy, with_room

st.set_page_config(page_title="ClaimShield", page_icon="🛡️", layout="wide")
HERE = Path(__file__).parent
SAMPLES = HERE / "samples"

st.markdown(ui.CSS, unsafe_allow_html=True)


# ---------------- cached resources ----------------
@st.cache_resource(show_spinner="Training the Random Forest on labelled claims …")
def get_model():
    rf, metrics, imp = ml.train()
    return ml.make_scorer(rf), metrics, imp


@st.cache_data
def get_claims():
    return ml.make_claims()


scorer, METRICS, IMPORTANCE = get_model()
try:
    API_KEY = st.secrets.get("GEMINI_API_KEY", "")
    MODEL = st.secrets.get("GEMINI_MODEL", None)
except Exception:  # no secrets file (e.g. running locally without a key)
    API_KEY, MODEL = "", None


# ---------------- PDF reading ----------------
def pdf_text(data):
    """Text with table rows kept on one line (words grouped by their y position)."""
    pages = []
    with fitz.open(stream=data, filetype="pdf") as doc:
        for page in doc:
            rows, out = {}, []
            for w in page.get_text("words"):
                rows.setdefault(round(w[1] / 3), []).append(w)
            for y in sorted(rows):
                out.append(" ".join(w[4] for w in sorted(rows[y], key=lambda w: w[0])))
            pages.append("\n".join(out))
        n = doc.page_count
    return "\n".join(pages), n, pages


def ocr_text(data):
    import pytesseract
    from PIL import Image
    txt = []
    with fitz.open(stream=data, filetype="pdf") as doc:
        for page in list(doc)[:20]:  # all pages of a normal estimate (capped for speed)
            pix = page.get_pixmap(dpi=200)
            txt.append(pytesseract.image_to_string(Image.open(io.BytesIO(pix.tobytes("png")))))
    return "\n".join(txt)


def read_documents(pol_bytes, est_bytes, status, use_ai):
    readby = {}
    status.write("**01 · READ** — extracting text from both PDFs")
    pol_txt, pol_pages, _ = pdf_text(pol_bytes)
    est_txt, _, _ = pdf_text(est_bytes)
    scanned = len(est_txt.replace(" ", "").replace("\n", "")) < 60
    status.write(f"Policy: {pol_pages} page(s), {len(pol_txt):,} characters · Estimate: {'scanned image' if scanned else 'typed PDF'}")

    status.write("**02 · UNDERSTAND** — turning the policy into a rules table")
    policy = estimate = None
    if API_KEY and use_ai:
        try:
            data, used = ai.extract("policy", pol_bytes, API_KEY, MODEL)
            policy = ai.clean_policy(data); readby["policy"] = f"AI · {used}"
        except Exception as e:
            status.write(f"AI policy reading failed ({str(e)[:80]}) — using keyword reader")
        try:
            data, used = ai.extract("estimate", est_bytes, API_KEY, MODEL)
            estimate = ai.clean_estimate(data, categorize)
            if estimate["items"]:
                readby["estimate"] = f"AI {'vision OCR' if scanned else ''} · {used}".replace("  ", " ")
            else:
                estimate = None
        except Exception as e:
            status.write(f"AI estimate reading failed ({str(e)[:80]}) — using backup reader")
    if not policy:
        policy = keyword_policy(pol_txt); readby["policy"] = "Keyword reader (backup)"
    if not estimate:
        txt = est_txt
        if scanned:
            status.write("Running Tesseract OCR on the scanned estimate …")
            try:
                txt = ocr_text(est_bytes)
            except Exception as e:
                status.write(f"OCR unavailable: {e}")
        estimate = ai.clean_estimate(keyword_estimate(txt), categorize)
        readby["estimate"] = "Tesseract OCR + keyword reader" if scanned else "Keyword reader (backup)"
    status.write("**03 · PREDICT** — applying rules to each line item and scoring with the Random Forest")
    return policy, estimate, readby


def verify_tag(quote):
    """✓ with page number if the quote is found in the uploaded policy's own text, ⚠ otherwise."""
    pages = st.session_state.get("pol_pages")
    if not quote or not pages:
        return ""
    pg, ratio = ai.verify_quote(quote, pages)
    return (f"<span style='color:#15803d;font-style:normal;font-weight:600'>✓ found on p.{pg}</span>" if pg else
            "<span style='color:#b45309;font-style:normal;font-weight:600'>⚠ not found verbatim — verify</span>")


# ---------------- header ----------------
st.markdown(ui.HERO, unsafe_allow_html=True)
tab_check, tab_chat, tab_ins, tab_how, tab_about = st.tabs(["🔍 Check my estimate", "💬 Ask your policy", "📊 Insights", "⚙️ How it works", "ℹ️ About"])

# ================= CHECK =================
with tab_check:
    c1, c2, c3 = st.columns(3, gap="medium")
    pol_samples = {"SecureHealth Classic (sample)": "Policy_SecureHealth_Classic.pdf", "CareFirst Silver (sample)": "Policy_CareFirst_Silver.pdf"}
    est_samples = {"Gallbladder surgery (sample)": "Estimate_Gallbladder_Surgery.pdf",
                   "Gallbladder surgery — scanned copy (sample)": "Estimate_Gallbladder_Surgery_SCANNED.pdf",
                   "Cataract surgery (sample)": "Estimate_Cataract_Surgery.pdf"}
    with c1:
        st.markdown("<div class='sec'>Step 01</div><b style='font-size:17px'>Health policy wording</b>", unsafe_allow_html=True)
        up_pol = st.file_uploader("Upload policy PDF", type=["pdf"], key="up_pol")
        s_pol = st.selectbox("…or use a sample policy", ["—"] + list(pol_samples), key="s_pol")
    with c2:
        st.markdown("<div class='sec'>Step 02</div><b style='font-size:17px'>Hospital cost estimate</b>", unsafe_allow_html=True)
        up_est = st.file_uploader("Upload estimate PDF (typed or scanned)", type=["pdf"], key="up_est")
        s_est = st.selectbox("…or use a sample estimate", ["—"] + list(est_samples), key="s_est")
    with c3:
        st.markdown("<div class='sec'>Step 03</div><b style='font-size:17px'>About you</b>", unsafe_allow_html=True)
        years = st.number_input("Policy held for (years)", 0.0, 40.0, 4.0, 0.5)
        age = st.number_input("Patient age", 0, 110, 46)
        insurer_type = st.selectbox("Insurer type", ["Public sector", "Private general", "Standalone health"], index=1)
        ped = st.checkbox("Treatment is for a pre-existing disease")
        accident = st.checkbox("Hospitalisation is due to an accident")
        claimed = st.checkbox("I have already made a claim under this policy this year")
        avail_si = None
        if claimed:
            avail_si = st.number_input("Sum insured still available (₹) — enter 0 if fully used", 0, 100_000_000, 0, 10000,
                                       help="Balance left this policy year, including any restore/recharge benefit that applies to this treatment.")

    b1, b2, b3 = st.columns([1.2, 1.6, 3])
    run = b1.button("Analyse my estimate →", type="primary", use_container_width=True)
    demo = b2.button("⚡ One-click demo (sample policy + gallbladder estimate)", use_container_width=True)
    b3.markdown("<span class='ai-pill on'><i></i>AI reading is ON · Google Gemini</span>" if API_KEY else "<span class='ai-pill off'><i></i>AI key not set — using keyword reader + OCR</span>", unsafe_allow_html=True)
    consent = st.checkbox("I agree that **my uploaded PDFs are sent to Google Gemini**, a third-party AI service, to be read; Google's data-use terms apply to that processing. "
                          "ClaimShield keeps documents only in temporary application session memory on its server and saves no database copy. "
                          "If unticked, uploads are read offline by the keyword reader. (The built-in samples are fictional and always use AI.)",
                          value=False, disabled=not API_KEY, key="consent")

    def get_bytes(upload, sample_name, table):
        if upload is not None:
            return upload.getvalue(), upload.name
        if sample_name != "—":
            f = table[sample_name]
            return (SAMPLES / f).read_bytes(), f
        return None, None

    if demo:
        pol = ((SAMPLES / "Policy_SecureHealth_Classic.pdf").read_bytes(), "Policy_SecureHealth_Classic.pdf")
        est = ((SAMPLES / "Estimate_Gallbladder_Surgery.pdf").read_bytes(), "Estimate_Gallbladder_Surgery.pdf")
        run = True
    else:
        pol, est = get_bytes(up_pol, s_pol, pol_samples), get_bytes(up_est, s_est, est_samples)

    if run:
        if not (pol[0] and est[0]):
            st.warning("Please upload (or pick a sample for) both the policy and the estimate.")
        else:
            with st.status("Analysing …", expanded=True) as status:
                # a sample only if the user picked the built-ins — never inferred from a file name
                is_sample = bool(demo or (up_pol is None and up_est is None and s_pol != "—" and s_est != "—"))
                policy, estimate, readby = read_documents(pol[0], est[0], status, use_ai=is_sample or consent)
                if not estimate["items"]:
                    status.update(label="Couldn't find line items in the estimate", state="error")
                    st.stop()
                status.write("**04 · SHOW** — building your risk report")
                status.update(label=f"Done · policy read by {readby['policy']} · estimate read by {readby['estimate']}", state="complete", expanded=False)
            st.session_state.pop("items_editor", None)
            st.session_state["ver"] = st.session_state.get("ver", 0) + 1  # fresh widget ids for the new policy's rule editor
            _t, _n, _pages = pdf_text(pol[0])
            st.session_state.update(pol_bytes=pol[0], pol_text=_t, pol_pages=_pages, chat=[], ai_ok=is_sample or consent)
            st.session_state.update(policy=policy, est=estimate, readby=readby, files=(pol[1], est[1]), what=None)

    if "policy" in st.session_state:
        policy, est, readby = st.session_state.policy, st.session_state.est, st.session_state.readby
        ctx = {"years_held": years, "age": age, "insurer_type": ["Public sector", "Private general", "Standalone health"].index(insurer_type), "pre_existing": ped,
               "accident": accident, "available_si": avail_si}
        R = analyze(policy, est, ctx, scorer)
        pct = round(100 * R["at_risk"] / R["total"]) if R["total"] else 0

        st.divider()
        h, panel = ui.results_panel(R, est)
        components.html(panel, height=h)
        if R["unknowns"]:
            st.warning("**Could not confirm from the policy:** " + ", ".join(R["unknowns"]) + ". "
                       "ClaimShield does **not** treat a missing rule as \"no restriction\" — affected items are marked *Check*, and the ₹ at risk may be "
                       "understated. Verify these with your insurer/TPA or set them in *Rules extracted from your policy* below.", icon="⚠️")
        rc = R["recon"]
        if rc and not rc["ok"]:
            st.error(f"**Bill check:** the line items read from the estimate add up to ₹{fmt(rc['sum'])}, but the estimate's printed total is ₹{fmt(rc['stated'])} "
                     f"(difference ₹{fmt(abs(rc['diff']))}). A line may have been missed or misread — correct the amounts in the line-by-line table before relying on this report.", icon="🧾")
        elif rc:
            st.success(f"**Bill check passed:** line items add up to the estimate's printed total of ₹{fmt(rc['stated'])}.", icon="🧾")
        else:
            st.info("**Bill check:** no printed total was found on the estimate, so the line items could not be reconciled. Please compare the total above with your estimate.", icon="🧾")
        if R["senior_applied"]:
            st.info(f"Age-based co-payment applied: patient age {age} ≥ {int(policy['senior_copay']['age'])} → total co-pay {R['copay']:g}%. "
                    "(Policies often apply this by age at entry — check yours.)", icon="👵")

        # ---- what-if + actions ----
        w, a = st.columns(2, gap="large")
        with w:
            with st.container(border=True, key="card1"):
                st.markdown("#### What if I switch rooms?")
                if R["rent"]:
                    cap, cur = R["cap"], R["rent"]
                    st.caption(f"Current room ₹{fmt(cur)}/day" + (f" · your cap ₹{fmt(cap)}/day" if cap else " · no cap in policy"))
                    default = int(cap if cap and cur > cap else cur)
                    new = st.slider("Room rent per day (₹)", 500, int(max(cur * 1.5, default + 1000)), default, 500)
                    alt_R = analyze(policy, with_room(est, new), ctx, scorer)
                    m1, m2, m3 = st.columns(3)
                    m1.metric("At risk now", f"₹{fmt(R['at_risk'])}")
                    m2.metric("At risk after switch", f"₹{fmt(alt_R['at_risk'])}")
                    m3.metric("Rejection avoided", f"₹{fmt(max(0, R['at_risk'] - alt_R['at_risk']))}")
                    diff = R["total"] - alt_R["total"]
                    if diff:
                        st.caption(f"The {'cheaper' if diff > 0 else 'costlier'} room also {'lowers' if diff > 0 else 'raises'} the hospital bill by ₹{fmt(abs(diff))}.")
                else:
                    st.caption("No room rent found in the estimate.")
        with a:
            with st.container(border=True, key="card2"):
                st.markdown("#### What to do before admission")
                by = lambda key: sum(d["amt"] for r in R["rows"] for d in r["ded"] if any(k in d["reason"] for k in key))
                acts = []
                if R["wait"]:
                    acts.append(f"**Waiting period:** {R['wait']['condition']} isn't covered until {int(R['wait']['months'])} months of cover. Confirm with the insurer/TPA and arrange ₹{fmt(R['total'])}.")
                if R["ratio"] < 1:
                    acts.append(f"**Ask for a room at or below ₹{fmt(R['cap'])}/day.** The room cap triggers ₹{fmt(by(['Room rent', 'Proportionate']))} of cuts on room, doctor, OT and nursing charges.")
                if by(["Non-payable"]):
                    acts.append(f"**Keep ₹{fmt(by(['Non-payable']))} ready** for non-payable consumables and admin charges, or check for a consumables add-on.")
                if R["sub"] and by(["Sub-limit"]):
                    acts.append(f"**Sub-limit of ₹{fmt(R['sub']['amount'])}** for {R['sub']['procedure']}: ask the hospital for a package within the limit.")
                if R["copay"]:
                    acts.append(f"**Co-pay {R['copay']:g}%:** budget ₹{fmt(by(['Co-payment']))} from your pocket.")
                if R["unknowns"]:
                    acts.append(f"**Verify before relying on this:** confirm {', '.join(R['unknowns']).lower()} with your insurer/TPA — they could not be confirmed from the policy.")
                if not acts:
                    acts.append("**No deductions found under the confirmed policy rules.** The insurer still decides the final claim.")
                acts.append("Get **cashless pre-authorisation** at least 48 hours before a planned admission.")
                st.markdown("\n".join(f"{i}. {t}" for i, t in enumerate(acts, 1)))

        # ---- line items ----
        with st.container(border=True, key="card3"):
            st.markdown("#### Line-by-line risk report")
            st.caption(f"Estimate read by {readby['estimate']} · **Status comes only from the policy rules.** "
                       "The *Simulated ML risk* column is a separate, indicative score from a model trained on synthetic claims — it never changes the status or the ₹ figures. "
                       "Edit a category or amount to re-check.")
            icon = {"Eligible under verified rules": "🟢 Eligible (verified rules)", "Verification required": "🔎 Verification required",
                    "Partially payable": "🟠 Partially payable", "Potentially non-payable": "🔴 Potentially non-payable"}
            df = pd.DataFrame([{"Item": r["description"], "Category": CATS[r["category"]], "Amount (₹)": r["amount"],
                                "Status": icon[r["status"]], "Simulated ML risk": r["prob"], "₹ at risk": round(r["at_risk"]),
                                "Why": " · ".join([f"{d['reason']}: ₹{fmt(d['amt'])}" for d in r["ded"]] + [f"⚠️ {f}" for f in r["flags"]]) or "Covered"} for r in R["rows"]])
            edited = st.data_editor(df, hide_index=True, use_container_width=True, disabled=["Item", "Status", "Simulated ML risk", "₹ at risk", "Why"],
                                    column_config={"Category": st.column_config.SelectboxColumn(options=list(CATS.values()), width="medium"),
                                                   "Amount (₹)": st.column_config.NumberColumn(format="%d", min_value=0, max_value=100_000_000),
                                                   "₹ at risk": st.column_config.NumberColumn(format="%d"),
                                                   "Simulated ML risk": st.column_config.ProgressColumn(min_value=0, max_value=1, format="percent"),
                                                   "Why": st.column_config.TextColumn(width="large")}, key="items_editor")
            inv = {v: k for k, v in CATS.items()}
            changed = False
            for i, (c, amt) in enumerate(zip(edited["Category"], edited["Amount (₹)"])):
                if inv[c] != est["items"][i]["category"]:
                    est["items"][i]["category"] = inv[c]; changed = True
                if amt is not None and max(0.0, float(amt)) != est["items"][i]["amount"]:
                    est["items"][i]["amount"] = max(0.0, float(amt)); changed = True
            if changed:
                st.rerun()
            st.markdown(f"**Total: ₹{fmt(R['total'])} · At risk: ₹{fmt(R['at_risk'])}**")
            with st.expander("Policy clauses behind each cut"):
                seen = set()
                for r in R["rows"]:
                    for d in r["ded"]:
                        key = d["reason"].split(":")[0].split(" ₹")[0]
                        if d["clause"] and key not in seen:
                            seen.add(key); st.markdown(f"**{d['reason']}** — <i>“{d['clause'][:220]}”</i> {verify_tag(d['clause'])}", unsafe_allow_html=True)

        # ---- rules ----
        with st.container(border=True, key="card4"):
            st.markdown(f"#### Rules extracted from your policy  \n<span style='font-size:13px;color:#0f766e'>Policy read by {readby['policy']} · "
                        "every rule is <b>Confirmed</b>, <b>Not applicable</b> (policy explicitly says no such limit) or <b>Unknown</b> (not found — never treated as covered). "
                        "Edit anything the reader got wrong.</span>", unsafe_allow_html=True)
            cl = policy.get("clauses") or {}
            stt = policy.setdefault("status", {})
            V = st.session_state.get("ver", 0)
            SOPT = {"confirmed": "✅ Confirmed", "not_applicable": "➖ Not applicable", "unknown": "⚠️ Unknown"}
            changed = False

            def rule_row(key, label, clause_key, widget):
                c1, c2, c3, c4 = st.columns([1.1, 1.6, 1.15, 2.6], vertical_alignment="top")
                c1.markdown(f"**{label}**")
                with c2:
                    widget()
                cur = stt.get(key, "unknown")
                new = c3.selectbox("Status", list(SOPT), format_func=SOPT.get, index=list(SOPT).index(cur), key=f"st_{key}_{V}", label_visibility="collapsed")
                if new != cur:
                    stt[key] = new; st.session_state["_rules_changed"] = True
                q = cl.get(clause_key) if clause_key else None
                c4.markdown(f"<div class='clause' style='margin-top:4px'>“{q[:200]}” {verify_tag(q)}</div>" if q else "<div class='clause' style='margin-top:4px'>No clause found</div>",
                            unsafe_allow_html=True)

            def setv(key, val, status_key):
                if policy.get(key) != val:
                    policy[key] = val; stt[status_key] = "confirmed"; st.session_state["_rules_changed"] = True

            types = {"none": "No cap", "amount": "₹ per day", "percent_si": "% of SI per day"}

            def cap_widget(field, skey):
                def w():
                    x, y = st.columns([1.2, 1])
                    t = x.selectbox(field, list(types), format_func=types.get, index=list(types).index(policy[field]["type"]), key=f"t_{field}_{V}", label_visibility="collapsed")
                    v = y.number_input(field, 0.0, 1_000_000.0, float(policy[field]["value"] or 0), key=f"v_{field}_{V}", label_visibility="collapsed")
                    setv(field, {"type": t, "value": v or None}, skey)
                return w

            si = st.number_input("Sum insured (₹)", 0, 100_000_000, int(policy.get("sum_insured") or 0), 50000, key=f"r_si_{V}")
            if (si or None) != policy.get("sum_insured"):
                policy["sum_insured"] = si or None; st.session_state["_rules_changed"] = True
            rule_row("room_cap", "Room-rent cap", "room", cap_widget("room_cap", "room_cap"))
            rule_row("icu_cap", "ICU cap", "icu", cap_widget("icu_cap", "icu_cap"))
            rule_row("proportionate", "Proportionate deduction", "proportionate",
                     lambda: setv("proportionate_deduction", st.checkbox("Applies", policy.get("proportionate_deduction", True), key=f"r_prop_{V}"), "proportionate"))
            rule_row("copay", "Co-payment", "copay",
                     lambda: setv("copay_pct", float(st.number_input("%", 0, 100, int(policy.get("copay_pct") or 0), key=f"r_cop_{V}", label_visibility="collapsed")), "copay"))
            sc = policy.get("senior_copay")
            rule_row("senior_copay", "Age-based co-pay", "senior",
                     lambda: st.markdown(f"{'+' if sc.get('additional') else ''}{sc['pct']:g}% from age {int(sc['age'])}" if sc else "None found"))
            rule_row("consumables", "Consumables", "consumables",
                     lambda: setv("consumables_excluded", st.checkbox("NOT payable", policy.get("consumables_excluded", False), key=f"r_cons_{V}"), "consumables"))
            rule_row("initial_waiting", "Initial waiting", "initial",
                     lambda: setv("initial_waiting_days", float(st.number_input("days", 0, 1000, int(policy.get("initial_waiting_days") or 0), key=f"r_iw_{V}",
                                                                                 label_visibility="collapsed")) or None, "initial_waiting"))
            rule_row("waiting", "Disease waiting periods", "waiting",
                     lambda: st.markdown(", ".join(f"{w['condition']} ({int(w['months'])} mo)" for w in policy["waiting_periods"]) or "None found"))
            rule_row("sublimits", "Sub-limits", "sublimits",
                     lambda: st.markdown(", ".join(f"{x['procedure']} ₹{fmt(x['amount'])}" for x in policy["sublimits"]) or "None found"))
            if st.session_state.pop("_rules_changed", False):
                st.rerun()
            st.markdown("**This claim:** " + (f"⚠️ {R['wait']['label']}" if R["wait"] else "waiting periods clear") + " · "
                        + (f"sub-limit ₹{fmt(R['sub']['amount'])} applies" if R["sub"] else "no sub-limit applies") + " · "
                        + (f"room over cap — insurer pays {R['ratio'] * 100:.1f}% of linked charges" if R["ratio"] < 1 else "room within cap")
                        + (f" · pre-existing waiting {int(policy['ped_months'])} months" if policy.get("ped_months") else ""))

        # ---- take action ----
        with st.container(border=True, key="card5"):
            st.markdown("#### Take action")
            ac1, ac2 = st.columns([1, 1.6], gap="large")
            with ac1:
                st.markdown("**📄 Your risk report**")
                st.caption("A one-page PDF with the numbers, every line item, the policy rules used and what to do before admission.")
                st.download_button("⬇️ Download PDF report", report.pdf_report(R, est, policy, readby, ctx),
                                   file_name="ClaimShield_risk_report.pdf", mime="application/pdf", type="primary", use_container_width=True)
            with ac2:
                st.markdown("**✉️ Email to the hospital billing desk**")
                subj, body, mailto = report.hospital_email(R, est, policy)
                st.caption(f"Subject: {subj}")
                st.text_area("Drafted email (edit before sending)", body, height=230, label_visibility="collapsed")
                st.link_button("Open in my email app", mailto)

# ================= ASK YOUR POLICY =================
with tab_chat:
    st.markdown("### 💬 Ask your policy")
    if "pol_bytes" not in st.session_state:
        st.info("Run a check first (or click the one-click demo on the first tab) — then ask anything about that policy here.")
    else:
        chat_ai = bool(API_KEY and st.session_state.get("ai_ok"))
        st.caption(f"Answering from **{st.session_state.files[0]}**" + (" with Google Gemini — every answer quotes the clause it relies on." if chat_ai else
                   " — offline mode (AI key not set, or AI consent not given for this upload), showing the closest matching clauses."))
        chat_hist = st.session_state.setdefault("chat", [])
        sugg = ["Is my surgery covered, and is there a waiting period?", "What is the room rent limit and what happens if I take a costlier room?",
                "Are consumables like gloves and PPE kits covered?", "Is there a co-payment?", "How many days before admission are pre-hospitalisation expenses covered?"]
        cols = st.columns(len(sugg))
        picked = None
        for c, q in zip(cols, sugg):
            if c.button(q, use_container_width=True):
                picked = q
        for m in chat_hist:
            with st.chat_message(m["role"], avatar="🛡️" if m["role"] == "assistant" else "🙂"):
                st.markdown(m["content"])
        q = st.chat_input("Ask about your policy — e.g. Is ambulance covered?") or picked
        if q:
            ans = None
            with st.spinner("Reading your policy …"):
                if chat_ai:
                    try:
                        R0 = analyze(st.session_state.policy, st.session_state.est,
                                     {"years_held": years, "age": age, "accident": accident, "pre_existing": ped, "available_si": avail_si}, None)
                        ctx_txt = (f"procedure {st.session_state.est.get('procedure')}, estimate Rs {fmt(R0['total'])}, room Rs {fmt(R0['rent'])}/day for {R0['days']} days, "
                                   f"policy held {years:g} years, patient age {age}, {'accident case' if accident else 'not an accident'}, "
                                   f"{'pre-existing disease' if ped else 'not pre-existing'}, "
                                   f"{'sum insured still available Rs ' + fmt(avail_si) if avail_si is not None else 'no earlier claims this year'}, "
                                   f"Rs {fmt(R0['at_risk'])} estimated at risk; rules not confirmed: {', '.join(R0['unknowns']) or 'none'}")
                        ans, _ = ai.ask(st.session_state.pol_bytes, chat_hist, q, API_KEY, ctx_txt, MODEL)
                    except Exception as e:
                        ans = None
                        st.session_state["chat_note"] = f"AI unavailable ({str(e)[:60]}) — showing matching clauses instead."
                if not ans:
                    hits = ai.keyword_answer(st.session_state.pol_text, q)
                    ans = ("Closest clauses in your policy:\n\n" + "\n\n".join(f"> {h}" for h in hits)) if hits else \
                          "I couldn't find this in the policy wording. Please check with your insurer or TPA."
            chat_hist.extend([{"role": "user", "content": q}, {"role": "assistant", "content": ans}])
            st.rerun()
        if chat_hist and st.button("Clear chat"):
            st.session_state.chat = []
            st.rerun()

# ================= INSIGHTS =================
with tab_ins:
    st.markdown("### Where the money is lost — rejection patterns across 3,000 claims")
    st.caption("Labelled synthetic claims built on Indian policy rules (room-rent caps, IRDAI non-payable list, co-pay, sub-limits, waiting periods). Download the CSV for Power BI.")
    df = get_claims()
    claims = df.groupby("claim_id").agg(billed=("billed", "first"), lost=("amount_lost", "sum"), ins=("insurer_type", "first"), room=("room_type", "first")).reset_index()
    claims["pct"] = claims.lost / claims.billed * 100
    k = st.columns(4)
    k[0].metric("Claims analysed", f"{len(claims):,}")
    k[1].metric("Had at least one deduction", f"{(claims.lost > 0).mean() * 100:.1f}%")
    k[2].metric("Average lost per claim", f"₹{fmt(claims.lost.mean())}")
    k[3].metric("Share of bill lost (avg)", f"{claims.pct.mean():.1f}%")
    g1, g2 = st.columns(2)
    reason = df.groupby("reason", as_index=False).amount_lost.sum()
    reason["crore"] = reason.amount_lost / 1e7
    g1.markdown("**₹ lost by reason (₹ crore)**")
    g1.altair_chart(alt.Chart(reason).mark_bar(color="#0f766e", cornerRadiusEnd=4).encode(
        x=alt.X("crore:Q", title="₹ crore"), y=alt.Y("reason:N", sort="-x", title=None, axis=alt.Axis(labelLimit=220)), tooltip=["reason", alt.Tooltip("crore:Q", format=".2f")]).properties(height=280), use_container_width=True)
    rooms = ["General ward", "Twin sharing", "Single private", "Deluxe", "ICU"]
    by_room = claims.groupby("room", as_index=False).pct.mean()
    g2.markdown("**% of bill lost, by room type**")
    g2.altair_chart(alt.Chart(by_room).mark_bar(cornerRadiusEnd=4).encode(
        x=alt.X("room:N", sort=rooms, title=None, axis=alt.Axis(labelAngle=0)), y=alt.Y("pct:Q", title="% of bill"),
        color=alt.Color("room:N", scale=alt.Scale(domain=rooms, range=["#99d5cd", "#5fbfb2", "#14b8a6", "#c2410c", "#9a3412"]), legend=None), tooltip=["room", alt.Tooltip("pct:Q", format=".1f")]).properties(height=280), use_container_width=True)
    g3, g4 = st.columns(2)
    by_ins = claims.groupby("ins", as_index=False).lost.mean()
    g3.markdown("**Average ₹ lost per claim, by insurer type**")
    g3.altair_chart(alt.Chart(by_ins).mark_bar(color="#0b1f2a", cornerRadiusEnd=4, size=60).encode(
        x=alt.X("ins:N", title=None, axis=alt.Axis(labelAngle=0)), y=alt.Y("lost:Q", title="₹"), tooltip=["ins", alt.Tooltip("lost:Q", format=",.0f")]).properties(height=260), use_container_width=True)
    with g4:
        st.markdown("**The ML model — Random Forest (simulated data)**")
        st.caption(f"{METRICS['trees']} trees · depth {METRICS['max_depth']} · trained on {METRICS['train_rows']:,} **simulated** labelled line items, tested on {METRICS['test_rows']:,}. "
                   "Accuracy shows the model learns the simulated rules — it is not validated on real insurer outcomes.")
        m = st.columns(2)
        m[0].metric("Accuracy", f"{METRICS['accuracy'] * 100:.1f}%")
        m[1].metric("AUC", f"{METRICS['auc']:.3f}")
        imp = IMPORTANCE.head(7)
        st.altair_chart(alt.Chart(imp).mark_bar(color="#14b8a6", cornerRadiusEnd=4).encode(
            x=alt.X("importance:Q", title="Feature importance", axis=alt.Axis(format="%")), y=alt.Y("feature:N", sort="-x", title=None, axis=alt.Axis(labelLimit=200, labelOverlap=False))).properties(height=230), use_container_width=True)
    st.download_button("⬇️ Download claims data (CSV for Power BI)", df.to_csv(index=False), "claims_synthetic.csv", "text/csv")

# ================= HOW =================
with tab_how:
    st.markdown("### How ClaimShield works")
    h = st.columns(4)
    steps = [("01 · READ", "OCR & text extraction", "PyMuPDF pulls text from typed PDFs. Scanned pages are read by Gemini's vision model, with Tesseract OCR as the offline backup."),
             ("02 · UNDERSTAND", "LLM (GenAI)", "Google Gemini turns a long policy into a rules table — room cap, proportionate deduction, exclusions, waiting periods, sub-limits, co-pay — with the exact clause. A keyword reader is the fallback."),
             ("03 · PREDICT", "Rules engine + ML", "Applies the rules to every line item to compute ₹ at risk; a scikit-learn Random Forest trained on simulated labelled claims gives an indicative risk score. Every rule shows whether it was confirmed, not applicable or unknown."),
             ("04 · SHOW", "Streamlit web app", "Risk report with Eligible / Verification required / Partially payable / Potentially non-payable, the clause behind each cut, a “switch room” simulator and an analytics view.")]
    for ci, (col, (n, t, d)) in enumerate(zip(h, steps)):
        with col.container(border=True, key=f"cardhow{ci}"):
            st.markdown(f"<span style='color:#0f766e;font-family:monospace;font-size:12px'>{n}</span>", unsafe_allow_html=True)
            st.markdown(f"**{t}**")
            st.caption(d)
    with st.container(border=True, key="card6"):
        st.markdown("**Why bills get cut — the four traps**")
        t1, t2 = st.columns(2)
        t1.markdown("- **Room-rent cap → proportionate cut:** a room above your cap cuts doctor, OT and nursing charges in the same ratio.\n- **Non-payable consumables:** gloves, PPE kits, syringes, admission kits, registration charges.")
        t2.markdown("- **Waiting periods & sub-limits:** cataract, hernia, gallbladder, joint replacement often carry 2–4 year waits and caps.\n- **Co-pay:** a fixed % of every admissible claim that you pay yourself.")

# ================= ABOUT =================
with tab_about:
    st.markdown(ui.ABOUT_HERO, unsafe_allow_html=True)
    a1, a2 = st.columns(2, gap="large")
    with a1:
        with st.container(border=True, key="card7"):
            st.markdown("#### The problem")
            st.markdown("Patients find out what their health insurer won't pay only at discharge — after the money is spent. "
                        "Room-rent caps, proportionate deductions, non-payable items, sub-limits, co-pay and waiting periods are buried in 30–40 page policy wordings that few people read.")
        with st.container(border=True, key="card8"):
            st.markdown("#### What ClaimShield does")
            st.markdown("- Reads the **policy** and the **hospital estimate** (typed or scanned)\n"
                        "- Turns the policy into a **rules table** with the exact clause behind each rule\n"
                        "- Shows **₹ at risk on every line item** with a rules-based status (eligible, verify, partially payable, non-payable)\n"
                        "- Lets the patient test **\"what if I switch rooms?\"** before admission")
    with a2:
        with st.container(border=True, key="card9"):
            st.markdown("#### Technology")
            st.markdown("| Layer | Tool |\n|---|---|\n| Text extraction & OCR | PyMuPDF, Tesseract |\n| GenAI rule extraction | Google Gemini |\n"
                        "| Rules engine | Python |\n| Rejection model | scikit-learn Random Forest |\n| Web app & hosting | Streamlit Community Cloud |")
        with st.container(border=True, key="card10"):
            st.markdown("#### Data & privacy")
            st.markdown("- **No database.** Uploaded files are held only in temporary application session memory on the server. With your consent they are sent to Google Gemini for reading, under Google's data-use terms.\n"
                        "- The ML model is trained on **labelled synthetic claims** built on Indian policy rules (IRDAI non-payable list, room-rent caps, co-pay, sub-limits, waiting periods).\n"
                        "- Sample insurers, policies and hospitals are **fictional**.")
    with st.container(border=True, key="card11"):
        st.markdown("#### Limitations & next steps")
        st.markdown("- The ML score is **simulated**: the production version needs **real claim outcomes** to train and validate it, plus a database for accounts and saved reports\n"
                    "- Room-category limits (e.g. \"single private room\") instead of ₹ caps, and restore/recharge benefit rules\n"
                    "- Direct integration with insurer / TPA pre-authorisation")
    st.caption("ClaimShield is an academic prototype and not insurance, medical or financial advice. Always confirm coverage with your insurer or TPA.")

st.markdown(ui.FOOTER, unsafe_allow_html=True)
