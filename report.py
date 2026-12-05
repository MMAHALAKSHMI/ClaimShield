"""ClaimShield outputs: a PDF risk report and a drafted email to the hospital billing desk."""
import io
from datetime import date
from urllib.parse import quote

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from engine import CATS, fmt

TEAL, INK, ORANGE, MUTED = colors.HexColor("#0f766e"), colors.HexColor("#0b1f2a"), colors.HexColor("#c2410c"), colors.HexColor("#6b7f8c")
ss = getSampleStyleSheet()
B = ParagraphStyle("b", parent=ss["BodyText"], fontName="Helvetica", fontSize=9, leading=12.5, textColor=INK)
SM = ParagraphStyle("sm", parent=B, fontSize=7.8, leading=10, textColor=MUTED)
H = ParagraphStyle("h", parent=B, fontName="Helvetica-Bold", fontSize=12, leading=15, spaceBefore=12, spaceAfter=5)
KP = ParagraphStyle("kp", parent=B, leading=21)
RS = "Rs. "  # built-in PDF fonts have no ₹ glyph


def _r(n):
    return RS + fmt(n)


def _txt(s):
    return str(s or "").replace("₹", RS).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _actions(R):
    by = lambda keys: sum(d["amt"] for r in R["rows"] for d in r["ded"] if any(k in d["reason"] for k in keys))
    a = []
    if R["wait"]:
        a.append(f"Waiting period: {R['wait']['condition']} is not covered until {int(R['wait']['months'])} months of continuous cover. Confirm with the insurer/TPA and arrange {_r(R['total'])}.")
    if R["ratio"] < 1:
        a.append(f"Ask for a room at or below {_r(R['cap'])}/day. The room-rent cap triggers {_r(by(['Room rent', 'Proportionate']))} of cuts on room, doctor, OT and nursing charges.")
    if by(["Non-payable"]):
        a.append(f"Keep {_r(by(['Non-payable']))} ready for non-payable consumables and admin charges, or check for a consumables add-on.")
    if R["sub"] and by(["Sub-limit"]):
        a.append(f"Sub-limit of {_r(R['sub']['amount'])} for {R['sub']['procedure']}: ask the hospital for a package price within the limit.")
    if R["copay"]:
        a.append(f"Co-pay {R['copay']:g}%: budget {_r(by(['Co-payment']))} from your pocket.")
    if R.get("unknowns"):
        a.append(f"Verify before relying on this report: {', '.join(R['unknowns']).lower()} could not be confirmed from the policy.")
    a.append("Get cashless pre-authorisation from the insurer/TPA before a planned admission.")
    return a


def pdf_report(R, est, policy, readby, ctx):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title="ClaimShield risk report")
    pct = round(100 * R["at_risk"] / R["total"]) if R["total"] else 0
    s = []
    head = Table([[Paragraph("<font color='white' size='18'><b>ClaimShield</b></font><br/><font color='#99f6e4' size='9'>Pre-admission insurance risk report</font>", B),
                   Paragraph(f"<para alignment='right'><font color='white' size='8.5'>Generated {date.today():%d %b %Y}</font></para>", B)]],
                 colWidths=[120 * mm, 58 * mm])
    head.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), INK), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                              ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 9)]))
    s += [head, Spacer(1, 8)]
    info = [["Patient", _txt(est.get("patient") or "—"), "Hospital", _txt(est.get("hospital") or "—")],
            ["Treatment", _txt(est.get("procedure") or "—"), "Policy", _txt(policy.get("plan") or policy.get("insurer") or "—")],
            ["Room", f"{_r(R['rent'])}/day x {R['days']} day(s)" if R["rent"] else "—", "Policy held", f"{ctx['years_held']:g} years"]]
    t = Table([[Paragraph(f"<b>{a}</b>", SM), Paragraph(b, B), Paragraph(f"<b>{c}</b>", SM), Paragraph(d, B)] for a, b, c, d in info],
              colWidths=[22 * mm, 67 * mm, 22 * mm, 67 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -2), .3, colors.HexColor("#e3e9ee"))]))
    s += [t, Spacer(1, 10)]
    kp = Table([[Paragraph(f"<font size='8' color='#c7d2d8'>HOSPITAL ESTIMATE</font><br/><font size='16' color='white'><b>{_r(R['total'])}</b></font>", KP),
                 Paragraph(f"<font size='8' color='#c7d2d8'>INSURER LIKELY PAYS</font><br/><font size='16' color='white'><b>{_r(R['payable'])}</b></font><br/><font size='8' color='#c7d2d8'>{100 - pct}% of the bill</font>", KP),
                 Paragraph(f"<font size='8' color='#ffe4d6'>AT RISK - YOU MAY PAY</font><br/><font size='16' color='white'><b>{_r(R['at_risk'])}</b></font><br/><font size='8' color='#ffe4d6'>{pct}% of the bill</font>", KP)]],
               colWidths=[59 * mm, 59 * mm, 60 * mm])
    kp.setStyle(TableStyle([("BACKGROUND", (0, 0), (1, 0), INK), ("BACKGROUND", (2, 0), (2, 0), ORANGE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                            ("LINEAFTER", (0, 0), (1, 0), 2, colors.white)]))
    s += [kp]
    if R.get("unknowns"):
        s += [Spacer(1, 6), Paragraph(f"<font color='#b45309'><b>Could not confirm from the policy:</b> {_txt(', '.join(R['unknowns']))}. "
                                      "Missing rules are not treated as covered; the amount at risk may be understated. Verify with the insurer/TPA.</font>", B)]
    rc = R.get("recon")
    if rc:
        s += [Paragraph(("<font color='#15803d'><b>Bill check passed:</b> line items match the printed total of " + _r(rc["stated"]) + ".</font>") if rc["ok"] else
                        (f"<font color='#c2410c'><b>Bill check failed:</b> line items add up to {_r(rc['sum'])} but the printed total is {_r(rc['stated'])}.</font>"), B)]

    groups = {}
    for r in R["rows"]:
        for d in r["ded"]:
            k = d["reason"].split(":")[0].split(" (")[0]
            k = "Room rent above cap" if k.startswith("Room rent") else "Proportionate cut" if k.startswith("Proportionate") else k
            groups[k] = groups.get(k, 0) + d["amt"]
    if groups:
        s.append(Paragraph("Why the insurer will cut", H))
        g = Table([[k, _r(v)] for k, v in sorted(groups.items(), key=lambda t: -t[1])] + [["Total at risk", _r(R["at_risk"])]], colWidths=[130 * mm, 48 * mm])
        g.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Helvetica", 9), ("ALIGN", (1, 0), (1, -1), "RIGHT"), ("TEXTCOLOR", (1, 0), (1, -2), ORANGE),
                               ("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 9.5), ("LINEABOVE", (0, -1), (-1, -1), .6, INK),
                               ("LINEBELOW", (0, 0), (-1, -2), .3, colors.HexColor("#e3e9ee"))]))
        s.append(g)

    s.append(Paragraph("Line-by-line check", H))
    rows = [["Item", "Category", "Amount", "Status", "Sim. ML", "At risk"]]
    st_col = {"Eligible under verified rules": colors.HexColor("#15803d"), "Verification required": colors.HexColor("#1d4ed8"),
              "Partially payable": colors.HexColor("#b45309"), "Potentially non-payable": ORANGE}
    st_short = {"Eligible under verified rules": "Eligible", "Verification required": "Verify", "Partially payable": "Partial", "Potentially non-payable": "Non-payable"}
    style = [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6f4f2")),
             ("FONT", (0, 1), (-1, -1), "Helvetica", 8.2), ("ALIGN", (2, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LINEBELOW", (0, 0), (-1, -1), .3, colors.HexColor("#e3e9ee"))]
    for i, r in enumerate(R["rows"], 1):
        why = "; ".join([_txt(d["reason"]) for d in r["ded"]] + [_txt(f) for f in r.get("flags", [])]) or "Covered"
        rows.append([Paragraph(f"{_txt(r['description'])}<br/><font size='7' color='#6b7f8c'>{why}</font>", ParagraphStyle("c", parent=B, fontSize=8.2, leading=10)),
                     CATS[r["category"]], fmt(r["amount"]), st_short[r["status"]], f"{r['prob'] * 100:.0f}%", fmt(r["at_risk"]) if r["at_risk"] > 0.5 else "-"])
        style.append(("TEXTCOLOR", (3, i), (3, i), st_col[r["status"]]))
    rows.append(["Total", "", fmt(R["total"]), "", "", fmt(R["at_risk"])])
    style += [("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 8.5)]
    t = Table(rows, colWidths=[70 * mm, 30 * mm, 20 * mm, 24 * mm, 14 * mm, 20 * mm], repeatRows=1)
    t.setStyle(TableStyle(style))
    s.append(t)

    s.append(Paragraph("What to do before admission", H))
    for i, a in enumerate(_actions(R), 1):
        s.append(Paragraph(f"{i}. {_txt(a)}", B))

    s.append(Paragraph("Policy rules used", H))
    cap = policy.get("room_cap") or {}
    capt = "No cap" if cap.get("type") == "none" else (f"{cap['value']:g}% of sum insured per day (= {_r(R['cap'])})" if cap.get("type") == "percent_si" else f"{_r(cap.get('value'))} per day")
    stt = R.get("status", {})
    lab = lambda k: {"confirmed": " [confirmed]", "not_applicable": " [not applicable]"}.get(stt.get(k), " [UNKNOWN - verify]")
    icu = policy.get("icu_cap") or {}
    icut = "No cap" if icu.get("type") in (None, "none") else (f"{icu['value']:g}% of sum insured per day" if icu.get("type") == "percent_si" else f"{_r(icu.get('value'))} per day")
    rules = [["Sum insured", _r(policy.get("sum_insured")) if policy.get("sum_insured") else "—"], ["Room-rent cap", capt + lab("room_cap")], ["ICU cap", icut + lab("icu_cap")],
             ["Proportionate deduction", ("Applies" if policy.get("proportionate_deduction") else "Not mentioned") + lab("proportionate")],
             ["Consumables", ("Not payable" if policy.get("consumables_excluded") else "Covered") + lab("consumables")],
             ["Co-payment", f"{R.get('copay', policy.get('copay_pct') or 0):g}%" + (" (incl. age-based)" if R.get("senior_applied") else "") + lab("copay")],
             ["Sub-limits", (", ".join(f"{x['procedure']}: {_r(x['amount'])}" for x in policy.get("sublimits") or []) or "None found") + lab("sublimits")],
             ["Waiting periods", (", ".join(f"{w['condition']} ({int(w['months'])} mo)" for w in policy.get("waiting_periods") or []) or "None found") + lab("waiting")]]
    t = Table([[Paragraph(f"<b>{a}</b>", SM), Paragraph(_txt(b), B)] for a, b in rules], colWidths=[40 * mm, 138 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -2), .3, colors.HexColor("#e3e9ee"))]))
    s += [t, Spacer(1, 4), Paragraph(f"Policy read by: {_txt(readby.get('policy'))} · Estimate read by: {_txt(readby.get('estimate'))}", SM)]

    s += [Spacer(1, 14), Paragraph("ClaimShield is an academic prototype built by M Mahalakshmi, PGP, IIM Kozhikode, under the guidance of Dr. Radhakrishnan Pillai "
                                   "(Information Sciences). This report is an estimate based on the documents provided and is not insurance, medical or financial advice. "
                                   "The final claim decision rests with the insurer/TPA. The ML score is from a model trained on simulated claims and is indicative only.", SM)]
    doc.build(s)
    return buf.getvalue()


def hospital_email(R, est, policy):
    by = lambda keys: sum(d["amt"] for r in R["rows"] for d in r["ded"] if any(k in d["reason"] for k in keys))
    proc = est.get("procedure") or "the planned procedure"
    patient = est.get("patient") or "[Patient name]"
    asks = []
    if R["ratio"] < 1:
        asks.append(f"Could you please allot a room within Rs. {fmt(R['cap'])} per day? My policy caps room rent at this amount; the current room "
                    f"(Rs. {fmt(R['rent'])}/day) would lead to a proportionate deduction of about Rs. {fmt(by(['Room rent', 'Proportionate']))} on room, doctor, OT and nursing charges.")
    if R["sub"] and by(["Sub-limit"]):
        asks.append(f"My policy has a sub-limit of Rs. {fmt(R['sub']['amount'])} for {R['sub']['procedure']}. Is a package price within this limit available?")
    if by(["Non-payable"]):
        items = sorted({r["description"] for r in R["rows"] for d in r["ded"] if "Non-payable" in d["reason"]})
        asks.append("The following items are non-payable under my policy. Could they be included in the procedure/package charges, or itemised clearly: " + "; ".join(items) + ".")
    asks.append("Please share the revised estimate and initiate the cashless pre-authorisation with my insurer/TPA.")
    body = (f"Dear Billing & Insurance Desk,\n\nI am writing about the cost estimate for {proc} for {patient}"
            f"{' at ' + est['hospital'] if est.get('hospital') else ''}. Before admission I have checked the estimate against my health insurance policy"
            f"{' (' + policy['plan'] + ')' if policy.get('plan') else ''} and would request the following:\n\n"
            + "\n\n".join(f"{i}. {a}" for i, a in enumerate(asks, 1))
            + "\n\nThank you for your help.\n\nRegards,\n[Your name]\n[Phone number]\n[Policy number]")
    subject = f"Request for revised estimate within insurance limits – {proc}"
    return subject, body, f"mailto:?subject={quote(subject)}&body={quote(body)}"
