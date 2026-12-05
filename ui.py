"""ClaimShield visual layer: global styles, animated hero, animated results panel."""
import html
import json

CSS = """<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"], .stMarkdown, .stButton button, input, textarea, select { font-family: 'Plus Jakarta Sans', system-ui, sans-serif !important; }
.block-container, [data-testid="stMainBlockContainer"] { padding-top: 3.4rem !important; max-width: 1260px; }
footer, #MainMenu { visibility: hidden; }

/* ---- background: soft colour glows + faint dot grid, slowly drifting ---- */
.stApp, [data-testid="stApp"] {
  background:
    radial-gradient(900px 520px at 8% -8%, rgba(20,184,166,.20), transparent 60%),
    radial-gradient(760px 460px at 102% 6%, rgba(249,115,22,.11), transparent 62%),
    radial-gradient(1000px 640px at 50% 108%, rgba(15,118,110,.14), transparent 62%),
    linear-gradient(180deg, #eef6f4 0%, #f6f8f7 45%, #eef4f6 100%) !important;
  background-attachment: fixed !important;
}
.stApp::before { content: ""; position: fixed; inset: 0; pointer-events: none; z-index: 0;
  background-image: radial-gradient(rgba(11,31,42,.07) 1px, transparent 1.2px); background-size: 22px 22px;
  -webkit-mask-image: linear-gradient(180deg, rgba(0,0,0,.9), rgba(0,0,0,.25)); mask-image: linear-gradient(180deg, rgba(0,0,0,.9), rgba(0,0,0,.25)); }
.stApp::after { content: ""; position: fixed; width: 520px; height: 520px; border-radius: 50%; pointer-events: none; z-index: 0;
  right: -160px; top: 38%; background: radial-gradient(circle, rgba(20,184,166,.16), transparent 65%); filter: blur(10px);
  animation: glowdrift 18s ease-in-out infinite; }
@keyframes glowdrift { 0%,100% { transform: translate(0,0); } 50% { transform: translate(-220px,-120px); } }
[data-testid="stHeader"] { background: transparent !important; }
[class*="st-key-card"], [data-testid="stVerticalBlockBorderWrapper"] { background: #ffffff !important; padding: 1.1rem 1.3rem !important;
  box-shadow: 0 6px 24px -16px rgba(11,31,42,.35); border-color: rgba(15,118,110,.14) !important; }

/* ---- entrance animations ---- */
@keyframes fadeUp { from { opacity: 0; transform: translateY(18px); } to { opacity: 1; transform: none; } }
[class*="st-key-card"], [data-testid="stVerticalBlockBorderWrapper"] { animation: fadeUp .6s cubic-bezier(.2,.7,.2,1) both; border-radius: 18px !important;
  transition: transform .25s ease, box-shadow .25s ease; background: #fff; }
[class*="st-key-card"]:hover, [data-testid="stVerticalBlockBorderWrapper"]:hover { transform: translateY(-3px); box-shadow: 0 14px 34px -14px rgba(11,31,42,.25); }

/* ---- tabs as pills ---- */
.stTabs [data-baseweb="tab-list"], .stTabs [role="tablist"] { gap: 6px; border: 0 !important; background: #e9efee; padding: 6px; border-radius: 999px; width: fit-content; }
.stTabs [role="tablist"]::after, .stTabs [role="tablist"]::before { display:none !important; }
.stTabs [data-baseweb="tab"], .stTabs [role="tab"] { border: 0 !important; border-radius: 999px; padding: 8px 18px; height: auto; font-weight: 600; transition: background .2s; }
.stTabs [role="tab"][aria-selected="true"] { background: #fff !important; box-shadow: 0 2px 8px rgba(0,0,0,.08); }
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] { display: none; }

/* ---- buttons ---- */
.stButton button, .stDownloadButton button { border-radius: 12px; font-weight: 700; transition: transform .15s ease, box-shadow .2s ease; }
.stButton button:hover, .stDownloadButton button:hover { transform: translateY(-2px); box-shadow: 0 10px 22px -10px rgba(15,118,110,.6); }
.stButton button[kind="primary"] { background: linear-gradient(110deg,#0f766e 0%,#14b8a6 45%,#0f766e 60%,#0f766e 100%); background-size: 250% 100%;
  border: 0; animation: shine 3.5s linear infinite; }
@keyframes shine { 0% { background-position: 100% 0; } 100% { background-position: -150% 0; } }

/* ---- upload boxes ---- */
[data-testid="stFileUploaderDropzone"] { border: 2px dashed #9fd3cc; border-radius: 14px; background: #f4fbfa; transition: all .2s; }
[data-testid="stFileUploaderDropzone"]:hover { border-color: #0f766e; background: #e6f4f2; }

/* ---- metrics ---- */
[data-testid="stMetricValue"] { font-weight: 800; letter-spacing: -.5px; font-size: 1.75rem !important; }
.sec { font-size: 12px; font-weight: 700; letter-spacing: 1.2px; color: #0f766e; text-transform: uppercase; margin-bottom: 2px; }
.clause { font-size: 12.5px; color: #6b7f8c; font-style: italic; margin-top: -6px; }
.ai-pill { display:inline-flex; align-items:center; gap:8px; padding:8px 14px; border-radius:999px; font-size:13px; font-weight:600; }
.ai-pill.on { background:#e8f6ec; color:#15803d; } .ai-pill.off { background:#fdf3e2; color:#b45309; }
.ai-pill i { width:8px; height:8px; border-radius:50%; background:currentColor; animation: pulse 1.6s infinite; }
@keyframes pulse { 0% { box-shadow: 0 0 0 0 currentColor; } 70% { box-shadow: 0 0 0 8px transparent; } 100% { box-shadow: 0 0 0 0 transparent; } }

/* ---- hero ---- */
.hero { position: relative; overflow: hidden; border-radius: 24px; padding: 38px 44px; margin-bottom: 18px; color: #fff;
  background: linear-gradient(120deg,#0b1f2a,#0f4c4a,#0f766e,#0b1f2a); background-size: 300% 300%; animation: drift 14s ease infinite; }
@keyframes drift { 0%,100% { background-position: 0% 50%; } 50% { background-position: 100% 50%; } }
.orb { position:absolute; border-radius:50%; filter: blur(40px); opacity:.45; animation: float 9s ease-in-out infinite; }
.orb.a { width:260px; height:260px; background:#14b8a6; right:-60px; top:-80px; }
.orb.b { width:200px; height:200px; background:#f97316; right:240px; bottom:-120px; opacity:.25; animation-delay:-4s; }
@keyframes float { 0%,100% { transform: translate(0,0); } 50% { transform: translate(-30px,25px); } }
.hero-row { position:relative; display:flex; align-items:center; gap:26px; }
.shield { width:92px; height:92px; flex:none; animation: bob 4s ease-in-out infinite; filter: drop-shadow(0 10px 24px rgba(20,184,166,.55)); }
@keyframes bob { 0%,100% { transform: translateY(0) rotate(-2deg); } 50% { transform: translateY(-8px) rotate(2deg); } }
.shield .tick { stroke-dasharray: 40; stroke-dashoffset: 40; animation: draw 1.2s .4s ease forwards; }
@keyframes draw { to { stroke-dashoffset: 0; } }
.hero h1 { font-size: 46px !important; font-weight: 800 !important; letter-spacing: -1.5px; margin: 0 !important; padding: 0 !important; color:#fff !important; line-height:1.05 !important; }
.hero .tag { font-size: 19px; opacity: .92; margin-top: 6px; }
.rot { display:inline-block; position:relative; height:1.35em; overflow:hidden; vertical-align:-0.36em; min-width: 330px; }
.rot span { position:absolute; left:0; top:0; white-space:nowrap; color:#5eead4; font-weight:700; opacity:0; animation: rot 12s infinite; }
.rot span:nth-child(2) { animation-delay: 3s; } .rot span:nth-child(3) { animation-delay: 6s; } .rot span:nth-child(4) { animation-delay: 9s; }
@keyframes rot { 0% { opacity:0; transform: translateY(100%); } 2%,24% { opacity:1; transform:none; } 26%,100% { opacity:0; transform: translateY(-100%); } }
.chips { position:relative; display:flex; gap:10px; flex-wrap:wrap; margin-top: 22px; }
.chips div { background: rgba(255,255,255,.1); border: 1px solid rgba(255,255,255,.18); backdrop-filter: blur(6px); padding: 8px 14px;
  border-radius: 999px; font-size: 13.5px; animation: fadeUp .6s both; }
.chips div:nth-child(2) { animation-delay: .1s; } .chips div:nth-child(3) { animation-delay: .2s; } .chips div:nth-child(4) { animation-delay: .3s; }
.chips b { color: #5eead4; }
.foot { margin-top: 48px; padding: 14px 0 6px; border-top: 1px solid #e3e9ee; text-align: center;
  font-size: 12px; color: #8a9aa5; line-height: 1.7; }
.foot b { color: #3d5260; font-weight: 600; }
</style>"""

HERO = """<div class="hero"><div class="orb a"></div><div class="orb b"></div>
<div class="hero-row">
 <svg class="shield" viewBox="0 0 64 64"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#5eead4"/><stop offset="1" stop-color="#0f766e"/></linearGradient></defs>
  <path d="M32 4 8 13v16c0 15 10.2 27.3 24 30 13.8-2.7 24-15 24-30V13z" fill="url(#g)" stroke="rgba(255,255,255,.6)" stroke-width="1.5"/>
  <path class="tick" d="m21 32 8 8 15-17" stroke="#fff" stroke-width="5" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>
 <div><h1>ClaimShield</h1>
  <div class="tag">Know your insurance rejection <b>before</b> you're discharged — spot
   <span class="rot"><span>room-rent proportionate cuts</span><span>non-payable consumables</span><span>waiting-period traps</span><span>sub-limits &amp; co-pay</span></span></div></div>
</div>
<div class="chips"><div>📄 Reads <b>40-page policies</b> in seconds</div><div>🧠 <b>GenAI</b> rule extraction</div><div>🌲 <b>Random Forest</b> risk score</div><div>🏥 <b>Line-by-line ₹</b> at risk</div></div>
</div>"""


ABOUT_HERO = """<div class="hero" style="padding:30px 40px"><div class="orb a"></div>
<div class="hero-row"><div>
 <div style="font-size:12px;letter-spacing:1.4px;text-transform:uppercase;color:#5eead4;font-weight:700">About this project</div>
 <h1 style="font-size:34px !important">ClaimShield</h1>
 <div class="tag">PGP, IIM Kozhikode &nbsp;·&nbsp; Information Sciences<br>Under the guidance of <b>Dr. Radhakrishnan Pillai</b></div>
</div></div></div>"""

FOOTER = """<div class="foot">🛡️ <b>ClaimShield</b> &nbsp;·&nbsp; Built by <b>M Mahalakshmi</b>, PGP, IIM Kozhikode
&nbsp;·&nbsp; Under the guidance of <b>Dr. Radhakrishnan Pillai</b>, Information Sciences<br>Academic prototype — not insurance advice</div>"""


def results_panel(R, est):
    """Animated KPI cards (count-up), split bar and waterfall of where the money goes. Rendered via components.html."""
    groups = {}
    for r in R["rows"]:
        for d in r["ded"]:
            k = ("Room rent above cap" if d["reason"].startswith("Room rent") else
                 "Proportionate cut" if d["reason"].startswith("Proportionate") else
                 "Non-payable items" if "Non-payable" in d["reason"] else
                 "Sub-limit" if d["reason"].startswith("Sub-limit") else
                 "Co-payment" if d["reason"].startswith("Co-pay") else
                 "Waiting period" if "aiting" in d["reason"] else d["reason"])
            groups[k] = groups.get(k, 0) + d["amt"]
    pct = round(100 * R["at_risk"] / R["total"]) if R["total"] else 0
    data = {"total": R["total"], "pay": R["payable"], "risk": R["at_risk"], "pct": pct,
            "steps": [[k, round(v)] for k, v in sorted(groups.items(), key=lambda t: -t[1])]}
    proc = html.escape(est.get("procedure") or "Hospitalisation")
    who = html.escape(" · ".join(x for x in [est.get("patient"), est.get("hospital")] if x))
    sub = f"{R['days']} day(s)" + (f" · room ₹{int(R['rent']):,}/day" if R["rent"] else "")
    n = len(data["steps"])
    height = 250 + 42 * (n + 2)
    return height, f"""
<link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;600;700;800&display=swap" rel="stylesheet">
<style>
*{{box-sizing:border-box}} body{{margin:0;font-family:'Plus Jakarta Sans',system-ui,sans-serif;color:#0b1f2a;background:transparent}}
.k{{display:grid;grid-template-columns:1.35fr 1fr 1fr 1fr;gap:12px}}
.c{{border-radius:18px;padding:18px 20px;background:#0b1f2a;color:#fff;opacity:0;animation:up .6s cubic-bezier(.2,.7,.2,1) forwards;position:relative;overflow:hidden}}
.c:nth-child(2){{animation-delay:.1s}}.c:nth-child(3){{animation-delay:.2s}}.c:nth-child(4){{animation-delay:.3s}}
.c.risk{{background:linear-gradient(135deg,#c2410c,#ea580c);box-shadow:0 0 0 0 rgba(234,88,12,.6);animation:up .6s .3s forwards, glow 2.2s 1.2s infinite}}
.c.ok{{background:linear-gradient(135deg,#15803d,#22c55e)}}
@keyframes up{{from{{opacity:0;transform:translateY(16px)}}to{{opacity:1;transform:none}}}}
@keyframes glow{{0%{{box-shadow:0 0 0 0 rgba(234,88,12,.55)}}70%{{box-shadow:0 0 0 14px rgba(234,88,12,0)}}100%{{box-shadow:0 0 0 0 rgba(234,88,12,0)}}}}
.l{{font-size:11.5px;letter-spacing:.9px;text-transform:uppercase;opacity:.72;font-weight:600}}
.v{{font-size:32px;font-weight:800;letter-spacing:-1px;margin-top:2px}} .s{{font-size:13px;opacity:.8}}
.p{{font-weight:700;font-size:17px;margin-top:4px;line-height:1.25}}
.split{{margin:18px 0 6px;height:18px;border-radius:999px;background:#e9efee;overflow:hidden;display:flex}}
.split div{{height:100%;width:0;transition:width 1.4s cubic-bezier(.2,.7,.2,1)}}
.lg{{display:flex;gap:18px;font-size:13px;color:#3d5260}} .lg i{{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px}}
.wf{{margin-top:20px;background:#fff;border:1px solid #e3e9ee;border-radius:18px;padding:18px 20px}}
.wf h3{{margin:0 0 12px;font-size:16px}}
.row{{display:grid;grid-template-columns:190px 1fr 110px;align-items:center;gap:12px;height:40px;font-size:14px}}
.track{{position:relative;height:24px}}
.bar{{position:absolute;top:0;height:100%;border-radius:7px;width:0;transition:width 1s cubic-bezier(.2,.7,.2,1),left 1s cubic-bezier(.2,.7,.2,1)}}
.amt{{text-align:right;font-weight:700;font-variant-numeric:tabular-nums}}
.neg{{color:#c2410c}} .pos{{color:#0f766e}}
</style>
<div class="k">
 <div class="c"><div class="l">Patient &amp; treatment</div><div class="p">{proc}</div><div class="s">{who}</div></div>
 <div class="c"><div class="l">Hospital estimate</div><div class="v" data-n="{data['total']}">₹0</div><div class="s">{sub}</div></div>
 <div class="c"><div class="l">Insurer likely pays</div><div class="v" data-n="{data['pay']}">₹0</div><div class="s">{100 - pct}% of the bill</div></div>
 <div class="c {'risk' if R['at_risk'] else 'ok'}"><div class="l">At risk — you may pay</div><div class="v" data-n="{data['risk']}">₹0</div><div class="s">{pct}% of the bill</div></div>
</div>
<div class="split"><div id="sp" style="background:linear-gradient(90deg,#0f766e,#14b8a6)"></div><div id="sr" style="background:linear-gradient(90deg,#ea580c,#c2410c)"></div></div>
<div class="lg"><span><i style="background:#14b8a6"></i>Insurer pays</span><span><i style="background:#ea580c"></i>At risk</span></div>
<div class="wf"><h3>Where your money goes</h3><div id="wf"></div></div>
<script>
const D = {json.dumps(data)};
const inr = n => '₹' + Math.round(n).toLocaleString('en-IN');
document.querySelectorAll('[data-n]').forEach((el, i) => {{
  const end = +el.dataset.n, t0 = performance.now() + 250 + i * 120, dur = 1300;
  const tick = t => {{ const p = Math.min(1, Math.max(0, (t - t0) / dur)); el.textContent = inr(end * (1 - Math.pow(1 - p, 3))); if (p < 1) requestAnimationFrame(tick); }};
  requestAnimationFrame(tick);
}});
const wf = document.getElementById('wf');
const rows = [['Hospital estimate', D.total, 0, '#0b1f2a', '']];
let left = D.total;
D.steps.forEach(([k, v]) => {{ left -= v; rows.push([k, v, left, '#ea580c', '−']); }});
rows.push(['Insurer pays', D.pay, 0, '#0f766e', '=']);
rows.forEach(([k, v, off, col, sign], i) => {{
  const r = document.createElement('div'); r.className = 'row';
  r.innerHTML = `<div>${{k}}</div><div class="track"><div class="bar" style="background:${{col}}"></div></div><div class="amt ${{sign==='−'?'neg':sign==='='?'pos':''}}">${{sign}} ${{inr(v)}}</div>`;
  wf.appendChild(r);
  const b = r.querySelector('.bar');
  setTimeout(() => {{ b.style.left = (100 * off / D.total) + '%'; b.style.width = Math.max(0.6, 100 * v / D.total) + '%'; }}, 500 + i * 220);
}});
setTimeout(() => {{ document.getElementById('sp').style.width = (100 - D.pct) + '%'; document.getElementById('sr').style.width = D.pct + '%'; }}, 400);
</script>"""
