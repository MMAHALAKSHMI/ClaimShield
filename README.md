# ClaimShield
Know your insurance rejection before you're discharged.

Upload a health-insurance policy PDF and a hospital cost estimate. ClaimShield:
1. **READ** – extracts text (PyMuPDF); scanned PDFs are read by Gemini vision, with Tesseract OCR as backup
2. **UNDERSTAND** – Google Gemini turns the policy into a rules table (room cap, proportionate deduction, exclusions, waiting periods, sub-limits, co-pay); a keyword reader is the fallback
3. **PREDICT** – a rules engine computes ₹ at risk per line item; a scikit-learn Random Forest trained on labelled synthetic claims scores rejection probability
4. **SHOW** – risk report, "switch room" simulator, and an insights dashboard (CSV export for Power BI)

## Deploy (Streamlit Community Cloud, free)
1. Put all files in the root of a GitHub repo (keep the `samples/` folder; `.streamlit/` is optional).
2. share.streamlit.io → Create app → pick the repo, branch `main`, file `app.py`.
3. Advanced settings → Secrets → paste:
   ```
   GEMINI_API_KEY = "your-key-from-aistudio.google.com"
   ```
4. Deploy. Without a key the app still works using the keyword reader + OCR.

Sample insurer, policies and hospitals are fictional. Training data is synthetic. Educational prototype — not insurance advice.
