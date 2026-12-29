# MindCare AI

MindCare AI is a Flask and MySQL mental-wellness application with personalized, experimental next-day mood estimation. The application does not provide diagnoses or clinical assessments.

## Phase 1

- Flask application factory
- Environment-based configuration
- MySQL connection module
- Relational database schema
- Health endpoints
- Security response headers
- Basic foundation tests

## Windows 11 setup

1. Install Python 3.11 and MySQL Server.
2. Create a virtual environment:
   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
3. Install dependencies:
   ```powershell
   python -m pip install -r requirements.txt
   ```
4. Copy `.env.example` to `.env` and configure local values.
5. Import the database schema:
   ```powershell
   mysql -u root -p < database\schema.sql
   ```
6. Start the application:
   ```powershell
   python app.py
   ```

Open `http://127.0.0.1:5000`.

## Test

```powershell
python -m unittest discover -s tests -v
```

## Security notes

- `.env` is ignored by Git and must contain the local secret and credentials.
- Use a long random `SECRET_KEY` outside local development.
- SMTP credentials must remain server-side.

## Phase 2

Phase 2 adds registration, HMAC-hashed OTP codes, Gmail SMTP delivery, account verification,
secure bcrypt passwords, login/logout sessions, password reset tokens, CSRF protection,
login/rate limiting, and protected dashboard access.

Before Phase 2 can use live database and email services:

1. Copy `.env.example` to `.env`.
2. Configure MySQL credentials and create/import the schema.
3. Configure a Gmail address and Google App Password.
4. Use `/api/auth/register` through the registration page to test the workflow.

## Phase 3 — Unified wellness dashboard

Phase 3 keeps mood, sleep, and activity tracking together on the authenticated Overview dashboard. It does not add separate tracker pages or duplicate tracking tables.

- The Overview has personalized welcome and profile details, check-in status, learning status, and three mood, sleep, and activity summary cards.
- Mood, sleep, and activity charts use actual records from the existing `daily_checkins` table. The dashboard shows a recent seven-record history with an edit action for today's record.
- A single daily check-in records a 1–5 emoji mood rating and optional sleep, work/study, and social hours together. Values are validated server-side and saved under the authenticated session's user ID.
- The navigation is Overview, Daily Check-in, AI Prediction, Analytics, Reports, Settings, and Logout. Reports and Settings remain placeholders.
- Each navigation item opens its own dashboard page; Mood, Sleep, and Activity charts remain together on Overview. Analytics is a separate page for actual-record summaries, and Daily Check-in has its own create/update form page.
- APIs: `GET /api/dashboard/overview`, `POST /api/checkin`, `GET /api/checkin/today`, `GET /api/checkin/history`, `PUT /api/checkin/today`, and `GET /api/learning/status`.
- Analytics are limited to the latest 365 days; missing values remain empty rather than being fabricated.

Run the test suite before advancing to the next phase:

```powershell
python -m unittest discover -s tests -v
```

## Phase 4 — Personalized learning and next-day mood estimation

Phase 4 adds a per-user model pipeline on top of the existing `daily_checkins` table. It does not alter or generate check-in history.

- A learning record must have a valid mood rating (1–5), a valid date, and optional hour values that are either missing or finite values within 0–24. Missing optional fields are preserved and are never filled with fabricated values. Invalid and duplicate-date records are excluded and reported.
- Check-ins without a mood are excluded from the learning count and supervised examples, but valid sleep and activity values from those records remain available to descriptive statistics.
- The initial learning gate is **60 valid mood records**, not 60 calendar days. After that, the user also needs at least 30 consecutive next-calendar-day examples (24 training and 6 validation examples) before evaluation can run.
- Feature rows use only dates before their target date. Models are evaluated in chronological order without random shuffling. The historical-average baseline is evaluated alongside Linear Regression and Ridge Regression. Random Forest is deferred until at least 120 complete training examples; CatBoost is intentionally not included.
- Activation requires at least 24 complete training examples and 6 later validation examples, MAE no greater than 1.0 mood point, and at least 10% lower MAE than the historical-average baseline. Failure leaves the model inactive. A rejected evaluation is not repeated until at least six additional valid records and six new consecutive examples exist. Replacement requires later records and a lower MAE than the active model on those same later records.
- Predictions are created only from a qualified model, use the user's own records, require a valid mood check-in for today, and estimate the next calendar day. The returned validation MAE is an error summary, not a confidence interval. Estimates are experimental and must not be treated as certain or clinical advice.
- Model metadata and prediction history remain user-scoped in `personal_models` and `mood_predictions`. Signed Joblib artifacts are stored under the ignored `instance/models/` directory, outside Flask's public `static/` directory.

### Apply the Phase 4 database migration

The existing MySQL schema already contains `daily_checkins`, `personal_models`, and `mood_predictions`. Apply the additive, rerunnable Phase 4 migration once per environment:

```powershell
mysql -u root -p < database\migrations_phase4.sql
```

The migration adds artifact/status metadata and validation constraints. It does not update historical check-in rows.

### Phase 4 APIs

- `GET /api/learning/status` — valid-record progress, quality exclusions, descriptive statistics, and recent history.
- `GET /api/model/status` — active and latest per-user model.
- `POST /api/model/train` — manually evaluate and, only if qualified, activate a model. User identity comes from the authenticated session.
- `GET /api/model/evaluation` — latest stored evaluation.
- `GET /api/prediction/next-day` — a saved next-day estimate, or an explicit unavailable status.
- `GET /api/prediction/history` — the authenticated user's saved estimates.

Training is user-initiated from the AI Prediction page; reaching 60 records alone never activates a model. Run all tests with `python -m unittest discover -s tests -v`.
