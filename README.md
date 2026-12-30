# FraudShield — Multi-Domain AI Fraud Detection Console

> **Simulated Data Notice:** This prototype runs strictly on simulated datasets (Sparkov card transactions, PaySim bank transfers, and synthetic login anomaly records). None of the identities, cards, accounts, or transactions are real consumer data.

---

## Active Scope & Model Architecture
1. **Payment & Card (`card` — Production):** Calibrated XGBoost Classifier (`sigmoid` Platt scaling) over 14 leak-free transactional, geo-distance, age, and strict-prior 1h/24h velocity features, returning **top 3 SHAP explanations** (risk-raising reasons ranked first on flagged alerts).
   - Validated policy thresholds: **`Review >= 0.30`**, **`Block >= 0.75`** (`rule_weight = 0.0`, so deterministic card rules provide context telemetry without overriding XGBoost).
2. **Bank Transfer (`bank_transfer` — Experimental):** Isotonic-calibrated Random Forest trained on a contiguous chronological tail (`steps 307..400`, `1.5M` rows) of PaySim (`6.36M` rows total) over 11 pre-transaction features (always-zero history columns removed; validation drain ablation included).
3. **Account Takeover (`account_takeover` — Rules Only):** Transparent additive **rule score** engine (`rule score = min(1.0, sum of triggered weights)`), with `Review >= 0.25` and `Block >= 0.55`. Solo VPN login (`+0.15`) remains `Legitimate` unless corroborated by a second signal.
4. *(E-commerce and Custom CSV pipelines remain hidden until non-random datasets are validated.)*

## Evaluation & Holdout Test Disclosure
- **No Test-Set Tuning:** All model selection (Logistic Regression, Random Forest, XGBoost), probability calibration (`val_fit`), calibration verification (`val_eval`), PaySim drain ablations (`val_eval`), and `Review`/`Block` threshold comparisons were executed strictly on training/validation splits (`data/card/fraudTrain.csv` and PaySim `step <= 560`).
- **Prior Test-Set Runs Disclosure:** The holdout test sets (`data/card/fraudTest.csv` and PaySim `steps 561..743`) **were evaluated in earlier Phase 3 runs** prior to subsequent calibration revisions, enforcing the `0.75` Block floor, and setting the `card` `Review` threshold to `0.30` from validation candidates.

## Security Architecture
- **Zero Default Secrets or Passwords:** `SECRET_KEY` and `ENTITY_HASH_SECRET` (`min_length=32`) are required via `.env`; placeholder markers are rejected at startup. `SEED_DEMO_USERS` defaults to `false` and requires explicit env credentials in development.
- **Authentication & Rate Limiting:** `bcrypt` password hashing, expiring HS256 JWT tokens (`verify_exp=True`), sliding-window login brute-force lockout (`429` + `Retry-After` + `AuditLog`), and server-side RBAC (`admin` vs `analyst`).
- **Entity Privacy & Export Hygiene:** Card numbers, account IDs, emails, and IPs are immediately masked (`****-****-****-0366`) and HMAC-SHA256 hashed for velocity lookbacks; raw card PII is stripped from stored attributes and CSV exports, and spreadsheet formula prefixes are neutralized.

---

## Local Setup & Run Guide

### 1. Backend & ML Setup (Python 3.11+)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
copy .env.example .env
```
Populate `.env` with unique generated secrets (`python -c "import secrets; print(secrets.token_urlsafe(36))"`), optional dev credentials (`SEED_DEMO_USERS=true`), and place Kaggle datasets under `data/` (`data/card/`, `data/bank_transfer/`, `data/account_takeover/`).

### 2. Train Models & Verify Automated Suite
```powershell
# Train active ML pipelines & export rules spec / holdout replay samples
.\.venv\Scripts\python.exe -m ml.train --domains card bank_transfer account_takeover

# Run all 31 backend, ML parity, calibration, SHAP, RBAC, and API tests
.\.venv\Scripts\python.exe -m pytest -c backend\pytest.ini backend\tests -v
```

### 3. Run the Backend & Frontend Locally
Open two terminals in the project root:

**Terminal 1 — FastAPI API (`http://127.0.0.1:8000`):**
```powershell
.\.venv\Scripts\uvicorn.exe backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — React + Vite + Chart.js UI (`http://127.0.0.1:5173`):**
```powershell
Push-Location frontend
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```
Verify production frontend type-check & bundle anytime with:
```powershell
Push-Location frontend; npm.cmd run build; Pop-Location
```

### 4. Screens & Input Flows
- **Login (`/`)**: Dark matte-black (`#09090B`) default + crisp Light (`#FAFAFA`) toggle, explicit Simulated Data notices.
- **Dashboard (`/`)**: Live DB KPIs, Chart.js risk trends, channel/category & location charts, domain filters.
- **Live Monitor (`/live-monitor`)**: Real-time replay of holdout samples with Start/Pause/Step/Reset/Speed controls (`0.5x`–`10x`) and slide-over SHAP/rule inspector.
- **Alerts Queue (`/alerts`)**: Unreviewed triage table with `J`/`K`/`F`/`S` keyboard triage, notes, Confirm Fraud / Mark Safe actions.
- **Check Transaction (`/check`)**: Dynamic domain schema form with Genuine & Risky sample presets.
- **CSV Upload (`/upload`)**: Drag/drop `.csv`, interactive header mapping, per-row validation error table, masked scored CSV download.
- **History (`/history`)**: Search, multi-attribute filters, pagination, slide-over inspection, and formula-safe CSV export.
- **Model Performance (`/models`)**: Chart.js calibration & model comparison plots, Block/Flagged confusion matrices, money impact, PaySim validation drain ablation, Card FN/FP summary, and ATO additive rule-score breakdown.
- **Settings (`/settings`)**: Server-enforced Admin controls for risk thresholds, user lifecycle, and immutable audit trail (`analyst` view is read-only).
